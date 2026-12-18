"""Tests for `parser.lettori`, `parser.rendi`."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from parser.lettori import pdf_allegati as pa


def _vert(x, top, bottom):
    return {"x0": x, "x1": x + 0.4, "top": top, "bottom": bottom, "width": 0.4, "height": bottom - top}


def test_bordi_orizzontali_dai_separatori_interrotti():
    rects = []
    for x in (0, 100, 200, 300):
        rects += [_vert(x, 0, 49.6), _vert(x, 50, 100)]
    chars = [{"text": "a", "x0": 40, "x1": 45, "top": 45, "bottom": 55}]
    pg = SimpleNamespace(rects=rects, horizontal_edges=[{"top": 100, "x0": 0, "x1": 300.4}], chars=chars)
    linee = pa.bordi_orizzontali(pg)
    a50 = sorted((round(l["x0"]), round(l["x1"] - 1.5)) for l in linee if abs(l["top"] - 50) < 1)
    assert a50 == [(100, 200), (200, 300)]
    pg.horizontal_edges += [{"top": 0, "x0": 0, "x1": 300.4}, {"top": 50, "x0": 0, "x1": 300.4}]
    assert pa.bordi_orizzontali(pg) == []


def test_righe_tolte_ricomposte():
    pezzi = [
        (-786.0, -774.0, 177.0, "Supplemento ordinario n. 42/L"),
        (-786.0, -776.0, 48.0, "27-9-2016"),
        (-785.0, -776.0, 524.0, "n"),
        (-780.0, -776.0, 529.0, "."),
        (-785.0, -776.0, 534.0, "226"),
        (-78.0, -68.0, 275.0, "— 998 —"),
    ]
    righe = pa._righe_tolte(sorted(pezzi))
    assert righe[0].startswith("27-9-2016 Supplemento ordinario") and righe[-1] == "— 998 —"


GU = Path(__import__("os").environ.get("GAZZETTA_PDF_DIR", "gazzetta_pdf")) / "so42_2016_226.pdf"


@pytest.mark.skipif(not GU.exists(), reason="PDF della Gazzetta assente")
def test_pagine_gu_raddrizzate(tmp_path):
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(GU))
    assert pa._ruotata(doc[1000]) == 0 and pa._ruotata(doc[1001]) == 90
    ac = pa.atti()["di-2016-183"]
    f, registro = pa.raddrizza(GU, [1001, 1002], tmp_path, tuple(ac["edizione"]))
    assert [r["rotazione"] for r in registro] == [0, 90]
    assert registro[1]["tolto"][-1] == "— 998 —"
    c = pa.contenuto_testo(
        "e", {"pagine": [1, 2], "edizione_atto": ac["edizione"], "tipo": "testo"}, f, {2: registro[1]["tolto"]}
    )
    tab = [e for e in c["elementi"] if e["tipo"] == "tabella"]
    assert len(tab) == 1 and tab[0]["celle"][0][0] == "ENTE/ORGANISMO FRUITORE" and not c["tabelle_discordi"]


def test_intestazione_vuota_fuori_dal_md():
    from parser.rendi import _Resa

    r = _Resa({})
    r.nodo({"tipo": "allegato", "num": "B", "id": "x/all-b", "etichetta": "Allegato B", "figli": []}, 0)
    assert r.out == []
    r.nodo(
        {
            "tipo": "allegato",
            "num": "C",
            "id": "x/all-c",
            "etichetta": "Allegato C",
            "figli": [{"tipo": "paragrafo", "num": "1", "id": "x/all-c/par-1", "testo": "testo", "figli": []}],
        },
        0,
    )
    assert r.out[0].startswith("## Allegato C")


def _ch(t, size, top):
    return {"text": t, "size": size, "top": top, "bottom": top + size, "x0": 0, "x1": 1}


def test_apice_col_centro_piu_in_alto():
    ln = {"text": "1 Il", "chars": [_ch("1", 5.42, 401.54), _ch("I", 9.24, 401.04), _ch("l", 9.24, 401.04)]}
    assert pa._apici_della_riga(ln) == [(0, 1, "1")]
    ln = {"text": "CO2", "chars": [_ch("C", 9.24, 400.0), _ch("O", 9.24, 400.0), _ch("2", 5.42, 403.82)]}
    assert pa._apici_della_riga(ln) == []
