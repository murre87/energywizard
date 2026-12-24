"""invoice_read.py - läs avgifter ur elräkning eller Tibber, lokalt (#1022).

Text från fakturan, en PDF med textlager eller ett foto (om tesseract finns)
tolkas på den här datorn. Inget skickas till en moln-OCR. Värden som inte
står i texten lämnas tomma - ingen tyst gissning. Bekräftelsen skriver
prisinställningarna först när ägaren tryckt Bekräfta, och servern läser om
samma underlag i stället för att lita på klientens tal.

Tibber-token används bara mot api.tibber.com och skickas aldrig tillbaka
till webbläsaren.
"""
from __future__ import annotations

import base64
import re
import shutil
import subprocess
import tempfile
import zlib
from pathlib import Path

AREAS = ("SE1", "SE2", "SE3", "SE4")

# Etikett -> fält. Första träffen vinner. Talet ska stå nära etiketten.
_LABELS = (
    ("transfer_ore", re.compile(
        r"(överföringsavgift|overforingsavgift|elöverföring|eloverforing|"
        r"nätavgift|natavgift|rörlig\s+nätavgift)", re.I)),
    ("tax_ore", re.compile(r"(energiskatt)", re.I)),
    ("markup_ore", re.compile(
        r"(påslag|paslag|rörligt\s+påslag|elhandlarens\s+påslag)", re.I)),
    ("buy_extra_ore", re.compile(
        r"(avgifter\s+vid\s+köp|totalt\s+påslag|summa\s+avgifter)", re.I)),
)

_ORE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(?:öre|ore)\s*/?\s*kwh", re.I)
_KR = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(?:kr|sek)\s*/?\s*kwh", re.I)
_AREA = re.compile(r"\b(SE[1-4])\b", re.I)
_VAT = re.compile(r"moms\s*(\d+(?:[.,]\d+)?)\s*%", re.I)
_FUSE = re.compile(r"(?:huvudsäkring|säkring)\s*(\d+)\s*A", re.I)


def _num(raw):
    return float(str(raw).replace(" ", "").replace(",", "."))


def _ore_near(text, start, end, window=80):
    chunk = text[end:min(len(text), end + window)]
    m = _ORE.search(chunk)
    if m:
        return _num(m.group(1))
    m = _KR.search(chunk)
    if m:
        return round(_num(m.group(1)) * 100.0, 3)
    return None


def parse_invoice_text(text):
    """Returnera bara fält som faktiskt står i texten."""
    raw = text or ""
    found = {
        "area": None,
        "vat_pct": None,
        "fuse_a": None,
        "transfer_ore": None,
        "tax_ore": None,
        "markup_ore": None,
        "buy_extra_ore": None,
        "sources": [],
    }
    m = _AREA.search(raw)
    if m:
        found["area"] = m.group(1).upper()
        found["sources"].append("elområde")
    m = _VAT.search(raw)
    if m:
        found["vat_pct"] = _num(m.group(1))
        found["sources"].append("moms")
    m = _FUSE.search(raw)
    if m:
        found["fuse_a"] = int(m.group(1))
        found["sources"].append("säkring")
    for field, label in _LABELS:
        hit = label.search(raw)
        if not hit:
            continue
        value = _ore_near(raw, hit.start(), hit.end())
        if value is None:
            continue
        found[field] = value
        found["sources"].append(field)
    parts = [found[k] for k in ("transfer_ore", "tax_ore", "markup_ore")
             if found[k] is not None]
    # Summan skrivs bara när överföring, skatt och påslag alla står i texten.
    # Saknas påslaget är köpavgiften ofullständig och lämnas tom.
    if found["buy_extra_ore"] is None and len(parts) == 3:
        found["buy_extra_ore"] = round(sum(parts), 3)
        found["sources"].append("summa")
    found["incomplete"] = (
        found["buy_extra_ore"] is None
        and any(found[k] is not None for k in ("transfer_ore", "tax_ore", "markup_ore"))
    )
    found["ok"] = any(found[k] is not None for k in (
        "area", "vat_pct", "transfer_ore", "tax_ore", "markup_ore", "buy_extra_ore"))
    found["savable"] = confirm_settings(found) is not None
    return found


def _pdf_strings(data: bytes):
    chunks = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        payload = match.group(1)
        header = data[max(0, match.start() - 180):match.start()]
        if b"/FlateDecode" in header:
            try:
                payload = zlib.decompress(payload)
            except zlib.error:
                continue
        for s in re.findall(rb"\((?:\\.|[^\\)])*\)", payload):
            inner = s[1:-1]
            inner = (inner.replace(rb"\n", b"\n").replace(rb"\r", b"")
                     .replace(rb"\t", b" ").replace(rb"\(", b"(")
                     .replace(rb"\)", b")").replace(rb"\\", b"\\"))
            try:
                chunks.append(inner.decode("latin-1"))
            except UnicodeDecodeError:
                continue
        for s in re.findall(rb"<([0-9A-Fa-f]+)>", payload):
            if len(s) % 2:
                continue
            try:
                chunks.append(bytes.fromhex(s.decode("ascii")).decode("latin-1"))
            except ValueError:
                continue
    return "\n".join(chunks)


def text_from_pdf(data: bytes):
    if not data.startswith(b"%PDF"):
        return "", "Filen är inte en PDF."
    text = _pdf_strings(data).strip()
    if len(text) < 8:
        return "", "PDF:en saknar läsbar text. Klistra in texten från fakturan i stället."
    return text, None


def text_from_image(data: bytes):
    tess = shutil.which("tesseract")
    if not tess:
        return "", "Fotot kunde inte läsas här. Klistra in texten från fakturan i stället."
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "invoice"
        src.write_bytes(data)
        try:
            out = subprocess.run(
                [tess, str(src), "stdout", "-l", "swe+eng"],
                capture_output=True, text=True, timeout=20, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return "", "Fotot kunde inte läsas här. Klistra in texten från fakturan i stället."
    text = (out.stdout or "").strip()
    if len(text) < 8:
        return "", "Fotot kunde inte läsas här. Klistra in texten från fakturan i stället."
    return text, None


def decode_upload(b64, kind):
    try:
        data = base64.b64decode(b64 or "", validate=False)
    except (ValueError, TypeError):
        return "", "Filen gick inte att läsa."
    if not data:
        return "", "Filen gick inte att läsa."
    if kind == "pdf":
        return text_from_pdf(data)
    if kind == "image":
        return text_from_image(data)
    return "", "Okänd filtyp."


def confirm_settings(parsed):
    """Bygg prisinställningar ur ett omläst underlag. Tomt fält skrivs inte."""
    if not parsed or not parsed.get("ok"):
        return None
    upd = {}
    if parsed.get("area") in AREAS:
        upd["price_area"] = parsed["area"]
        upd["price_country"] = "SE"
    if parsed.get("vat_pct") is not None and 0 <= parsed["vat_pct"] <= 50:
        upd["price_vat_pct"] = parsed["vat_pct"]
    if parsed.get("buy_extra_ore") is not None:
        upd["price_buy_extra"] = round(parsed["buy_extra_ore"] / 100.0, 5)
    return upd or None


TIBBER_URL = "https://api.tibber.com/v1-beta/gql"
TIBBER_QUERY = """
{
  viewer {
    homes {
      address { address1 postalCode city }
      meteringPointData { gridCompany gridAreaCode }
      currentSubscription {
        priceInfo { current { energy tax startsAt } }
      }
    }
  }
}
"""


def tibber_preview(token, fetch=None):
    """Hämta det Tibber faktiskt svarar. Inga påhittade nätavgifter."""
    token = (token or "").strip()
    if not token:
        return None, "Tibber-token saknas."
    fetch = fetch or _tibber_fetch
    try:
        payload = fetch(token)
    except Exception:
        return None, "Tibber svarade inte. Kontrollera token eller klistra in fakturan."
    homes = (((payload or {}).get("data") or {}).get("viewer") or {}).get("homes") or []
    if not homes:
        return None, "Tibber svarade inte. Kontrollera token eller klistra in fakturan."
    home = homes[0]
    meter = home.get("meteringPointData") or {}
    price = (((home.get("currentSubscription") or {}).get("priceInfo") or {}).get("current") or {})
    area = str(meter.get("gridAreaCode") or "").upper()
    energy = price.get("energy")
    tax = price.get("tax")
    preview = {
        "ok": True,
        "grid_company": meter.get("gridCompany") or None,
        "area": area if area in AREAS else None,
        "postal": (home.get("address") or {}).get("postalCode") or None,
        "city": (home.get("address") or {}).get("city") or None,
        "energy_kr": float(energy) if energy is not None else None,
        "tax_kr": float(tax) if tax is not None else None,
        "starts_at": price.get("startsAt"),
        "homes": len(homes),
    }
    preview["note"] = (
        "Tibber lämnar elhandlarens pris och energiskatt när de finns. "
        "Nätavgiften står på nätägarens faktura och gissas inte här."
    )
    return preview, None


def _tibber_fetch(token):
    import requests
    r = requests.post(
        TIBBER_URL,
        json={"query": TIBBER_QUERY},
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        timeout=8,
    )
    r.raise_for_status()
    return r.json()


def tibber_confirm_settings(preview):
    """Skriv bara elområdet. Nätavgift och påslag gissas inte ur Tibber."""
    if not preview or not preview.get("ok"):
        return None
    upd = {}
    if preview.get("area") in AREAS:
        upd["price_area"] = preview["area"]
        upd["price_country"] = "SE"
    return upd or None
