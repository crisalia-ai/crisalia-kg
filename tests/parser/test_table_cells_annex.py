"""Tests for `parser.lettori`, `parser.lettori.formex`."""

import pytest

from parser.lettori import pdf_allegati as pa

CELLA = {
    "formex": "occhio: cornea cristallino cristallin",
    "tu": "occhio: cornea congiuntiva cristallino",
    "decisione": "prova",
}


def _ocr(t, r):
    return {
        "letture": {"A": "a", "B": "b"},
        "pagine": [
            {"pagina": 446, "immagine_letta": "p.png", "righe": [{"tesseract": t, "rapidocr": r, "bbox": [0, 0, 1, 1]}]}
        ],
    }


def test_cella_decisa():
    el = [{"tipo": "tabella", "ordine": 1, "celle": [["occhio: cornea cristallino cristallin"]], "didascalia": None}]
    tu = pa.tu_sul_formex(
        el, _ocr("occhio: cornea congiuntiva cristallino", "occhio cornea congiuntiva cristallino"), [CELLA]
    )
    assert el[0]["celle"][0][0] == "occhio: cornea congiuntiva cristallino"
    d = tu["celle_decise"][0]
    assert d["formex"] == "occhio: cornea cristallino cristallin" and d["tolto"] == "cristallin"


def test_cella_decisa_senza_riscontro_nelle_letture():
    el = [{"tipo": "tabella", "ordine": 1, "celle": [["occhio: cornea cristallino cristallin"]], "didascalia": None}]
    with pytest.raises(ValueError):
        pa.tu_sul_formex(el, _ocr("occhio: cornea congiuntiva cristallino", "occhio cornea cristallino"), [CELLA])


def _ocr_riga(t):
    return {
        "letture": {"A": "a", "B": "b"},
        "pagine": [
            {"pagina": 445, "immagine_letta": "p.png", "righe": [{"tesseract": t, "rapidocr": t, "bbox": [0, 0, 1, 1]}]}
        ],
    }


def test_delta_solo_nel_pezzo_che_la_contiene():
    el = [
        {"tipo": "testo", "ordine": 1, "testo": "Δt tempo, durata dell'esposizione"},
        {"tipo": "testo", "ordine": 2, "testo": "altro testo senza la lettera"},
    ]
    sl = pa.seconda_lettura_ocr(el, _ocr_riga("At tempo, durata dell'esposizione"))
    assert sl["concordi_greche"] and sl["concordi_greche"][0]["solo_nel_pezzo"] and not sl["discordi"]


def test_delta_non_vale_fuori_dal_pezzo():
    el = [
        {"tipo": "testo", "ordine": 1, "testo": "Δx misura"},
        {"tipo": "testo", "ordine": 2, "testo": "una durata dell'esposizione"},
    ]
    sl = pa.seconda_lettura_ocr(el, _ocr_riga("At tempo, durata dell'esposizione"))
    assert not sl["concordi_greche"] and len(sl["discordi"]) == 1


def test_note_di_tabella_del_formex_segnate():
    import xml.etree.ElementTree as ET

    from parser.lettori.formex import Formex

    tbl = ET.fromstring(
        '<TBL COLS="1"><GR.NOTES><GR.ANNOTATION><ANNOTATION><P><DLIST><DLIST.ITEM><TERM>Nota 1</TERM>'
        "<DEFINITION>testo</DEFINITION></DLIST.ITEM></DLIST></P></ANNOTATION></GR.ANNOTATION></GR.NOTES>"
        '<CORPUS><ROW><CELL COL="1">a</CELL></ROW></CORPUS></TBL>'
    )
    fx = Formex.__new__(Formex)
    out = []
    fx._tabella_blocco(tbl, out)
    assert [e["tipo"] for e in out] == ["tabella", "testo"] and out[1]["nota_di_tabella"]
