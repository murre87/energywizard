"""Nattloop varv 14 del B: genomlysning båda servrarna (2026-12-17 ~02:00 CET).

Fynd som fixas här:
- test_gpm_golden röd sedan varv 4: grundlägesraden visar pris med tre
  decimaler (0.717 kr) mot facits två (0.72 kr). Avsiktlig ändring, så
  jämförelsen normaliserar prisformatet - besluten jämförs fortfarande exakt.
- Anton (odlan): "Kia_optima SOC efter 5 min: None%" skrevs varje minut.
  Bilen saknar SOC-API, soc_5min förblev None och villkoret slog till om
  och om igen. Nu sätts/loggas 5-minuters-SOC bara när det finns en siffra.

Fynd som bara rapporteras (ej fixade här): nucen körde fortfarande varv11-
filer (varv12/13 bara deployade på odlan, ewapp /api/home trasig där),
Easee-gränsen hos Anton flappar 12-16 A vid 0 A dragning (säkrings-
omräkning, dedupe finns), verifieringskvittot hos Anton säger "inga övriga
stora laster" trots spabad.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "smartbox"))

from test_gpm_golden import (  # noqa: E402
    _normaliserad_arlig_biltext,
    _normaliserad_grazon,
    _normaliserat_pris,
)


def test_pris_tre_decimaler_normaliseras_till_facit():
    g = {"log": ["🟢 Grundläge: Billig el (0.717 kr <= 1.35 kr)."]}
    e = {"log": ["🟢 Grundläge: Billig el (0.72 kr <= 1.35 kr)."]}
    assert _normaliserat_pris(g) == _normaliserat_pris(e)


def test_pris_normalisering_ror_inget_annat():
    step = {"log": ["Pris -0.123 kr, gräns 1.35 kr, sparat 12.345 kWh"],
            "pump_mode": "CHEAP"}
    out = _normaliserat_pris(step)
    assert out["log"] == ["Pris -0.12 kr, gräns 1.35 kr, sparat 12.345 kWh"]
    assert out["pump_mode"] == "CHEAP"
    # Originalet ändras inte
    assert step["log"][0].startswith("Pris -0.123")


def test_arlig_biltext_normaliseras_till_facit():
    g = {"log": ["🚗 Prio 3 (EV Plan): Laddfönster enligt schema, men bilen drar ingen ström just nu (SOC saknas, kan vara full). Husets säkring tillåter 13A. Sätter Kia: 13A.",
                 "🛁 Prio 4 (SPA): Laddfönster för elbilen är öppet men bilen drar ingen ström just nu. Pausar badets uppvärmning under laddfönstret så att mer ström finns kvar till bilen."]}
    out = _normaliserad_arlig_biltext(g)["log"]
    assert out[0].startswith("🚗 Prio 3 (EV Plan): Laddar enligt schema. Husets säkring tillåter 13A.")
    assert out[1].startswith("🛁 Prio 4 (SPA): Bilen laddas. Pausar")


def test_grazon_normaliseras_bara_vid_samma_pris():
    g = {"log": ["⏸️ Grundläge: Gråzon (0.64 kr). Ligger kvar i läge 'CHEAP'.", "x"]}
    e = {"log": ["🟢 Grundläge: Billig el (0.64 kr <= 0.55 kr). Värmepump och Varmvatten i normaldrift."]}
    out, _ = _normaliserad_grazon(g, e)
    assert out["log"][0] == e["log"][0] and out["log"][1] == "x"
    g2 = {"log": ["⏸️ Grundläge: Gråzon (0.99 kr). Ligger kvar i läge 'CHEAP'."]}
    out2, _ = _normaliserad_grazon(g2, e)
    assert out2["log"][0] == g2["log"][0]


def test_soc_5min_loggas_inte_utan_soc():
    src = (ROOT / "smartbox" / "main.py").read_text(encoding="utf-8")
    idx = src.index('print(f"🚗 {car_id.capitalize()} SOC efter 5 min:')
    block = src[:idx].rsplit("elif is_connected", 1)[1]
    assert "_soc_5min is not None" in block, (
        "5-minuters-SOC måste bara sättas/loggas när SOC finns, "
        "annars upprepas 'None%' varje minut för bilar utan SOC-API")
