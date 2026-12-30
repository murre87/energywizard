"""Discord-länk i ewapp + webdashboard (Emil 2026-12-30): synlig i
Inställningar/Om, öppnas externt, texter på alla språk."""
import json
import os

ROOT = os.path.join(os.path.dirname(__file__), "..")
URL = "https://discord.gg/S5MfnN6YAB"
KEYS = ["Gå med i Discord", "Discord-community",
        "Fråga andra användare, få hjälp och följ utvecklingen i EnergyWizards Discord."]


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def test_discord_lank_bada_granssnitt():
    for app in ("ewapp", "webdashboard"):
        js = _read(app, "static", "app.js")
        assert 'const DISCORD_URL = "' + URL + '"' in js, app
        assert js.count("DISCORD_URL") >= 2, app
        assert "Gå med i Discord" in js, app
        for line in js.splitlines():
            if "DISCORD_URL" in line and "href" in line:
                assert 'target="_blank"' in line and 'rel="noopener"' in line, (app, line)


def test_discord_texter_alla_sprak():
    langs = json.loads(_read("smartbox", "i18n", "languages.json"))
    assert len(langs) == 15
    for lang in langs:
        if lang == "sv":
            continue
        data = json.loads(_read("smartbox", "i18n", lang + ".json"))
        for key in KEYS:
            assert data.get(key), (lang, key)
