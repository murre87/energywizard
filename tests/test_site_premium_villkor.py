import pathlib, re
ROOT = pathlib.Path(__file__).resolve().parents[1] / "docs"
LANGS = ["", "en/", "fr/", "it/", "he/", "ja/", "ro/", "zh/", "is/", "de/", "ar/", "id/", "vi/", "pt/", "cs/"]
GAMMALT = ["gratis i beta", "free in beta", "gratis under betan", "free during the beta",
           "låg månadsavgift efter", "low monthly fee later", "Gratis i beta", "Free in beta"]
def test_premiumvillkor_alla_sprak():
    for lang in LANGS:
        s = (ROOT / lang / "index.html").read_text(encoding="utf-8")
        i = s.find("id=\"premium\"")
        assert i > 0, lang
        seg = s[i:i+6000]
        assert "49" in seg and "399" in seg, lang
        assert "30" in seg and "7" in seg, lang
        for g in GAMMALT:
            assert g not in s, (lang, g)
