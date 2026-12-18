"""Locates the pages of image-only annexes in the Official Gazette PDF."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from parser.config import carica

RX_CODICE = re.compile(r"\b\d{2}[A-Z]\d{4,5}\b")


def _cfg() -> dict:
    return carica()["aggiungi"]["gazzetta"]


def _sha(f: Path) -> str:
    return hashlib.sha256(f.read_bytes()).hexdigest()


def _confrontabile(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", (s or "").lower())


def _immagini(pagina) -> list:
    import pypdfium2.raw as pdfium_c

    return [o for o in pagina.get_objects() if o.type == pdfium_c.FPDF_PAGEOBJ_IMAGE]


def figure(atto_id: str, num: str, gz: dict, pdf: Path, cartella: Path) -> list[dict]:
    import pypdfium2 as pdfium

    from parser.lettori.pdf_allegati import bitmap_come_nella_pagina

    if _sha(pdf) != gz["sha256"]:
        raise ValueError("%s: il PDF della Gazzetta non ha lo sha256 della voce del registro" % pdf)
    cartella.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(pdf))
    out = []
    for p in gz["allegati"][num]:
        for k, o in enumerate(_immagini(doc[p - 1]), 1):
            img, verso = bitmap_come_nella_pagina(o)
            f = cartella / ("%s_all-%s_p%d_%d.png" % (atto_id, num, p, k))
            img.save(f)
            out.append(
                {"pagina": p, "immagine": str(f), "sha256": _sha(f), "dimensioni": list(img.size), "verso": verso}
            )
    return out
