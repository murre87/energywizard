"""#1022: fakturan läses lokalt och Tibber-avtal visas för bekräftelse.

Bara tal som står i texten tas med. Påslag som saknas gör inte en gissad
köpavgift. PDF utan textlager och foto utan tesseract säger till. Tibber
skriver bara elområdet.
"""
import base64
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import invoice_read as ir


TEXT = """
Ellevio AB
Elnätsfaktura
Elområde SE3
Huvudsäkring 20 A
Överföringsavgift 26,00 öre/kWh
Energiskatt 45,00 öre/kWh
Rörligt påslag 4,50 öre/kWh
Moms 25 %
"""


def _minimal_pdf(text):
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 10 100 Td ({safe}) Tj ET".encode("latin-1")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 200] /Contents 4 0 R /Resources<< /Font<< /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.1\n")
    offsets = [0]
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def test_laser_bara_det_som_star_i_texten():
    p = ir.parse_invoice_text(TEXT)
    assert p["area"] == "SE3"
    assert p["vat_pct"] == 25
    assert p["fuse_a"] == 20
    assert p["transfer_ore"] == 26.0
    assert p["tax_ore"] == 45.0
    assert p["markup_ore"] == 4.5
    assert p["buy_extra_ore"] == 75.5
    assert p["savable"] is True
    saved = ir.confirm_settings(p)
    assert saved["price_area"] == "SE3"
    assert saved["price_buy_extra"] == 0.755
    assert saved["price_vat_pct"] == 25


def test_saknat_paslag_gissar_inte_kopavgift():
    p = ir.parse_invoice_text("Överföringsavgift 26 öre/kWh\nEnergiskatt 45 öre/kWh\n")
    assert p["transfer_ore"] == 26
    assert p["tax_ore"] == 45
    assert p["markup_ore"] is None
    assert p["buy_extra_ore"] is None
    assert p["incomplete"] is True
    assert ir.confirm_settings(p) is None


def test_tom_text_hittar_inget():
    p = ir.parse_invoice_text("Tack för att du är kund.")
    assert p["ok"] is False
    assert ir.confirm_settings(p) is None


def test_pdf_med_textlager_lases_lokalt():
    pdf = _minimal_pdf("SE4 Overforingsavgift 31,5 ore/kWh Energiskatt 45 ore/kWh Paslag 3 ore/kWh")
    text, err = ir.text_from_pdf(pdf)
    assert err is None
    p = ir.parse_invoice_text(text)
    assert p["area"] == "SE4"
    assert p["transfer_ore"] == 31.5
    assert p["tax_ore"] == 45
    assert p["markup_ore"] == 3
    assert p["buy_extra_ore"] == 79.5


def test_pdf_utan_text_sager_till():
    text, err = ir.text_from_pdf(b"%PDF-1.1\n1 0 obj<<>>endobj\n")
    assert text == ""
    assert "saknar läsbar text" in err


def test_foto_utan_tesseract_sager_till(monkeypatch):
    monkeypatch.setattr(ir.shutil, "which", lambda name: None)
    text, err = ir.text_from_image(b"\xff\xd8fake")
    assert text == ""
    assert "Klistra in texten" in err


def test_tibber_skriver_bara_elomrade():
    def fake(token):
        assert token == "tok"
        return {"data": {"viewer": {"homes": [{
            "address": {"postalCode": "44330", "city": "Lerum"},
            "meteringPointData": {"gridCompany": "Lerum Energi", "gridAreaCode": "SE3"},
            "currentSubscription": {"priceInfo": {"current": {
                "energy": 0.12, "tax": 0.45, "startsAt": "2026-12-24T00:00:00+01:00"}}},
        }]}}}
    preview, err = ir.tibber_preview("tok", fetch=fake)
    assert err is None
    assert preview["area"] == "SE3"
    assert preview["grid_company"] == "Lerum Energi"
    assert preview["energy_kr"] == 0.12
    saved = ir.tibber_confirm_settings(preview)
    assert saved == {"price_area": "SE3", "price_country": "SE"}
    assert "price_buy_extra" not in saved


def test_tibber_utan_hem_ar_arligt():
    preview, err = ir.tibber_preview("tok", fetch=lambda token: {"data": {"viewer": {"homes": []}}})
    assert preview is None
    assert "Tibber svarade inte" in err
