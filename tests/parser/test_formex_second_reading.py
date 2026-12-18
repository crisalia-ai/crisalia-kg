"""Tests for `parser.lettori.pdf_allegati`."""

from parser.lettori.pdf_allegati import _a_pezzi, seconda_lettura_ocr, tu_sul_formex


def _ocr(*righe):
    return {
        "letture": {"A": "a", "B": "b"},
        "pagine": [
            {
                "pagina": 1,
                "immagine_letta": "p1.png",
                "righe": [{"bbox": [0, 0, 10, 10], "tesseract": a, "rapidocr": b} for a, b in righe],
            }
        ],
    }


def test_punteggiatura_dal_tu_parola_da_rivedere():
    el = [{"tipo": "testo", "ordine": 1, "testo": "λ = 400.nm per cornea cristallin"}]
    tu = tu_sul_formex(el, _ocr(("A = 400 nm per cornea cristallino", "λ = 400 nm per cornea cristallino")))
    assert el[0]["testo"] == "λ = 400 nm per cornea cristallin"
    assert [(s["formex"], s["tu"]) for s in tu["sostituzioni"]] == [("400.nm", "400 nm")]
    assert {p["lettura"] for p in tu["sostituzioni"][0]["prova"]} == {"tesseract", "rapidocr"}
    assert [(p["formex"], p["simili_nel_tu"]) for p in tu["parole_da_rivedere"]] == [("cristallin", ["cristallino"])]


def test_punteggiatura_da_una_sola_lettura_non_basta():
    el = [{"tipo": "testo", "ordine": 1, "testo": "fino a 400.nm"}]
    tu = tu_sul_formex(el, _ocr(("fino a 400 nm", "fino a 400nm")))
    assert el[0]["testo"] == "fino a 400.nm" and tu["sostituzioni"] == []


def test_a_pezzi_nell_ordine_delle_celle():
    assert _a_pezzi("occhio180400", ["occhiocornea", "180400"], 4)
    assert not _a_pezzi("180400occhio", ["occhiocornea", "180400"], 4)
    assert not _a_pezzi("occhioxy180400", ["occhiocornea", "180400"], 4)
    assert not _a_pezzi("600a700010001", ["600a700", "0001", "1"], 4)
    assert not _a_pezzi("occhiocornea", ["cornea occhio"], 4)


def test_decimale_non_si_tocca():
    el = [{"tipo": "testo", "ordine": 1, "testo": "valore 5,5 per t"}]
    tu = tu_sul_formex(el, _ocr(("valore 5 5 per t", "valore 5 5 per t")))
    assert el[0]["testo"] == "valore 5,5 per t" and tu["sostituzioni"] == []


def test_coppia_di_parole_in_una_cella():
    el = [{"tipo": "tabella", "ordine": 1, "celle": [["c.", "Cfr nota 1 per t"]]}]
    tu = tu_sul_formex(el, _ocr(("c. Cfr. nota 1 per t", "c. Cfr. nota 1 per t")))
    assert el[0]["celle"][0][1] == "Cfr. nota 1 per t"
    s = tu["sostituzioni"][0]
    assert (s["formex"], s["tu"], s["dove"]) == ("Cfr nota", "Cfr. nota", "elemento 1 (tabella, riga 1, cella 2)")


def test_formex_in_una_lettura_non_si_sostituisce():
    el = [{"tipo": "testo", "ordine": 1, "testo": "fino a 400.nm"}]
    tu = tu_sul_formex(el, _ocr(("fino a 400.nm", "fino a 400 nm"), ("e 400 nm", "e 400 nm")))
    assert el[0]["testo"] == "fino a 400.nm" and tu["sostituzioni"] == []


def test_variante_fuori_dalle_pagine_della_cella():
    el = [{"tipo": "testo", "ordine": 1, "testo": "intervallo fino a 400.nm"}]
    ocr = _ocr(("intervallo fino a", "intervallo fino a"))
    ocr["pagine"].append(
        {
            "pagina": 2,
            "immagine_letta": "p2.png",
            "righe": [{"bbox": [0, 0, 1, 1], "tesseract": "altro 400 nm", "rapidocr": "altro 400 nm"}],
        }
    )
    tu = tu_sul_formex(el, ocr)
    assert el[0]["testo"] == "intervallo fino a 400.nm" and tu["sostituzioni"] == []


def test_seconda_lettura_greche_e_pezzi():
    el = [
        {"tipo": "tabella", "ordine": 1, "celle": [["180-400 nm", "occhio: cornea congiuntiva"]]},
        {"tipo": "testo", "ordine": 2, "testo": "angolo α sotteso da una sorgente"},
    ]
    sl = seconda_lettura_ocr(
        el,
        _ocr(
            ("180-400 occhio: cornea", "180-400 occhio: cornea"),
            ("angolo a sotteso", "angolo a sotteso"),
            ("nulla di simile qui", "nulla di simile qui"),
        ),
    )
    assert sl["concordi"] == 0
    assert sl["concordi_a_pezzi"] == [{"pagina": 1, "riga": 1}]
    assert sl["concordi_greche"] == [{"pagina": 1, "riga": 2}]
    assert [d["riga"] for d in sl["discordi"]] == [3]
