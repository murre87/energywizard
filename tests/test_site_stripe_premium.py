import pathlib
ROOT=pathlib.Path(__file__).resolve().parents[1]/"docs"
LANGS=["","en/","fr/","it/","he/","ja/","ro/","zh/","is/","de/","ar/","id/","vi/","pt/","cs/"]
def test_stripe_links_all_languages():
    for lang in LANGS:
        s=(ROOT/lang/"index.html").read_text()
        assert "https://buy.stripe.com/7sY7sL2Lt7MO25jc7x5c400" in s, lang
        assert "https://buy.stripe.com/6oU8wP85N2su25jb3t5c401" in s, lang
        assert "49" in s and "399" in s
        if lang:
            assert "€" in s and "SEK" in s, lang


def test_site_preserves_house_id_to_stripe():
    # ?house=<hash> från app/mejl ska bli client_reference_id på
    # Stripe-knapparna (delad app.js för alla 15 språk).
    js = (ROOT / "app.js").read_text()
    assert "client_reference_id" in js
    assert "https://buy.stripe.com/7sY7sL2Lt7MO25jc7x5c400" in js
    assert "https://buy.stripe.com/6oU8wP85N2su25jb3t5c401" in js
    assert r"/^[A-Za-z0-9_-]{8,64}$/" in js  # aldrig gissat/trasigt id
