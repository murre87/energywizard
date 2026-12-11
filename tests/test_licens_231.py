"""#231: licenstext och upstream-notiser följer med i repot och i bilderna; inga påståenden om särskilt tillstånd
och inget telemetrivillkor som inskränker AGPL."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_licens_i_varje_bild():
    lic = (ROOT / "LICENSE").read_text()
    for d in ("smartbox", "ewapp", "webdashboard", "telemetry-collector"):
        assert (ROOT / d / "LICENSE").read_text() == lic, f"{d}/LICENSE skiljer sig från rotens LICENSE"
    assert "COPY LICENSE" in (ROOT / "smartbox/Dockerfile").read_text()
    assert "cp /src/LICENSE" in (ROOT / "ha-addon/smartbox/Dockerfile").read_text()
    # ewapp/webdashboard/telemetry kopierar hela sin katalog, så LICENSE i katalogen
    # följer med in i bilden (även .dhi-varianterna kopierar samma katalog).
    assert "COPY ewapp/ ." in (ROOT / "ewapp/Dockerfile").read_text()
    assert "COPY webdashboard/ ." in (ROOT / "webdashboard/Dockerfile").read_text()
    assert "COPY . ." in (ROOT / "telemetry-collector/Dockerfile").read_text()
    assert "COPY . ." in (ROOT / "telemetry-collector/Dockerfile.dhi").read_text()


def test_ftw_upstream_notiser_och_andringar():
    d = ROOT / "smartbox/ftw_drivers"
    for f, min_b in (("UPSTREAM-LICENSE", 500), ("UPSTREAM-NOTICE", 500), ("UPSTREAM-LICENSING.md", 500), ("UPSTREAM-THIRD_PARTY_NOTICES.md", 150)):
        assert (d / f).stat().st_size > min_b, f
    notice = (d / "NOTICE.md").read_text()
    assert "har gett sitt OK" not in notice and "deye-svk.lua" in notice


def test_inget_anvandningsvillkor_for_telemetrin():
    for f in ("README.md", "README.en.md", "ha-addon/smartbox/DOCS.md", "docs/kunskapsbank/faq.html", "docs/en/kunskapsbank/faq.html"):
        t = (ROOT / f).read_text()
        assert "villkor för att använda" not in t and "condition for using" not in t, f
        assert "AGPL" in t, f


def test_pahittade_ftw_drivrutiner_borta():
    # easee.lua/zaptec.lua togs bort uppströms som påhittade registerkartor;
    # de får inte komma tillbaka vid en synk (#560-städningen).
    d = ROOT / "smartbox/ftw_drivers"
    assert not (d / "easee.lua").exists()
    assert not (d / "zaptec.lua").exists()
    # Molndrivrutinerna är de riktiga vägarna och ska finnas kvar.
    assert (d / "easee_cloud.lua").is_file()
    assert (d / "zaptec_cloud.lua").is_file()
