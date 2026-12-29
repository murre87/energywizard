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

def test_bara_verifierad_besparing_far_betalkrav():
    # Permanent regel 2026-12-29: betalkrav bara vid verifierad besparing,
    # annars förlängs gratisperioden automatiskt 30 dagar i taget.
    sv = (ROOT / "index.html").read_text(encoding="utf-8")
    assert sv.count("Bara hus med verifierad besparing får betalkrav") == 2
    assert "förlängs gratisperioden automatiskt med 30 dagar i taget" in sv
    en = (ROOT / "en" / "index.html").read_text(encoding="utf-8")
    assert en.count("Only homes with a verified saving get a payment request") == 2
    for lang in LANGS:
        s = (ROOT / lang / "index.html").read_text(encoding="utf-8")
        for gammalt in ("Efter 30 dagar krävs", "After 30 days an email",
                        "30 days free, then", "30 dagar gratis, sedan"):
            assert gammalt not in s, (lang, gammalt)
