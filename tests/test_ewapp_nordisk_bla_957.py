from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def test_ewapp_stram_tokens():
    # Stram är enda stilen (2027-01-02); tokens ur mocken, ljust och mörkt.
    css=(ROOT/"ewapp/static/stram.css").read_text()
    for token in ["--bg:#f4f6f8","--card:#fff","--txt:#0f172a","--acc:#0369a1","--bg:#090d13","--acc:#38bdf8"]:
        assert token in css, token
    assert "gradient" not in css
def test_sklearn_dependabot_tak():
    assert "scikit-learn" in (ROOT/".github/dependabot.yml").read_text()
