"""Serverar översättningarna (smartbox/i18n/) till webben och mobilappen, utan inloggning
(inloggningssidan och startguiden behöver dem också).

  GET /i18n/config         -> {"default": "sv", "languages": {"sv": "Svenska", "en": "English"}}
  GET /i18n/<språk>.json   -> ordlistan
  GET /i18n/i18n.js        -> översättningsmotorn
"""
import gzip
import hashlib
import json
import os
import re
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse, Response

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "i18n")
_NAME = re.compile(r"^(?:[a-z]{2,3}(?:-[A-Za-z]{2,4})?\.json|i18n\.js)$")


def languages() -> dict:
    try:
        with open(os.path.join(DIR, "languages.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"sv": "Svenska"}


def default_language() -> str:
    """Installationens språk: valt i startguiden eller inställningarna, annars Home Assistants språk (i18n_py.py),
    annars svenska."""
    try:
        import i18n_py
        lang = i18n_py.language(refresh_s=0)
    except Exception:
        lang = "sv"
    return lang if lang in languages() else "sv"


def _chosen() -> bool:
    """Har installationen ett språk (valt, eller Home Assistants)? Annars följer gränssnittet webbläsarens språk (#202)."""
    try:
        import ew_settings
        if ew_settings.get("language"):
            return True
        import i18n_py
        return bool(i18n_py.ha_language())
    except Exception:
        return False


_CACHE = {}


def _entry(path):
    st = path.stat()
    hit = _CACHE.get(str(path))
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2], hit[3], hit[4]
    raw = path.read_bytes()
    gz = gzip.compress(raw, compresslevel=6) if len(raw) > 1024 else None
    etag = hashlib.sha256(raw).hexdigest()[:32]
    _CACHE[str(path)] = (st.st_mtime_ns, st.st_size, raw, gz, etag)
    return raw, gz, etag


def register(app):
    @app.get("/i18n/config")
    def i18n_config():
        return JSONResponse({"default": default_language(), "chosen": _chosen(), "languages": languages()},
                            headers={"Cache-Control": "no-cache"})

    @app.get("/i18n/{name}")
    def i18n_file(name: str, request: Request = None):
        root = Path(DIR).resolve()
        # Request values select only existing trusted directory entries. They
        # are never concatenated into filesystem paths (including error paths).
        files = {p.name: p.resolve() for p in root.iterdir()
                 if _NAME.fullmatch(p.name) and p.is_file() and p.resolve().is_relative_to(root)}
        path = files.get(name)
        if path is None:
            return JSONResponse({"detail": "Finns inte"}, status_code=404)
        kind = "application/javascript" if path.suffix == ".js" else "application/json"
        # Laddtid 2026-12-22: ordlistorna är ~600 kB okomprimerat. Gzip när
        # klienten accepterar det, ETag/304 annars, och lång immutable-cache
        # bara med ?v=<innehållshash> (index/i18n.js sätter den; ny version =
        # ny URL, så gammal ordlista kan aldrig fastna). Utan ?v=: no-cache.
        raw, gz, etag = _entry(path)
        versioned = bool(request is not None and request.query_params.get("v"))
        use_gz = bool(gz) and request is not None and "gzip" in request.headers.get("accept-encoding", "")
        tag = f'"{etag}-gz"' if use_gz else f'"{etag}"'
        headers = {"Cache-Control": "public, max-age=31536000, immutable" if versioned else "no-cache",
                   "ETag": tag, "Vary": "Accept-Encoding"}
        if request is not None and tag in [t.strip() for t in request.headers.get("if-none-match", "").split(",")]:
            return Response(status_code=304, headers=headers)
        if use_gz:
            headers["Content-Encoding"] = "gzip"
            resp = Response(gz, media_type=kind, headers=headers)
        else:
            resp = Response(raw, media_type=kind, headers=headers)
        resp.path = str(path)   # som FileResponse hade (tester/introspektion)
        return resp
