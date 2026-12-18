"""Tests for `parser.config`, `parser.lettori`, `parser.struttura`."""

import re

from parser.config import carica
from parser.lettori import akn
from parser.struttura import Costruttore


def test_continuazione_fra_le_pagine():
    f = akn.LettoreAKN._continuazione
    intest = [["NOME", "CAS"], ["", "mg/m3"]]
    a = {"celle": intest + [["Piombo", "7439-92-1"]]}
    assert f((a, 465), {"pagina": 466, "celle": intest + [["Mercurio", "7439-97-6"]]}, [intest[0]]) == 2
    con_note = {"celle": [["* nota", ""], ["", ""]] + intest + [["Piombo", "1"]]}
    assert f((con_note, 476), {"pagina": 477, "celle": intest + [["x", "y"]]}, [["* nota", ""]]) == 2
    assert f((a, 465), {"pagina": 466, "celle": [["Salmonella", "2"]]}, [intest[0]]) == 0
    assert f((a, 465), {"pagina": 467, "celle": intest + [["x", "y"]]}, [intest[0]]) is None
    assert f((a, 465), {"pagina": 466, "celle": [["NOME", "CAS", "NOTE"], ["x", "y", "z"]]}, [intest[0]]) is None
    assert (
        f((a, 465), {"pagina": 466, "celle": [["VIRUS", "Classe"], ["x", "y"]]}, [intest[0], ["VIRUS", "Classe"]])
        is None
    )
    assert f(None, {"pagina": 466, "celle": intest}, []) is None


def test_parola_spezzata_nella_cella():
    b = Costruttore("lg-2012-03-07")
    b.apri_allegato("4", "Allegato 4")
    b.tabella([["Potere fonoisola nte", "dB"]])
    doc = b.documento(
        {"tipo": "lg", "numero": None, "anno": 2012, "data": None, "titolo": "x"},
        {"scelta": "docx"},
        {"tipo": "completo"},
    )
    tab = doc["allegati"][0]["figli"][0]
    assert tab["celle"][0][0] == "Potere fonoisolante"
    assert doc["_interno"]["testo_fonte"][tab["id"]]["celle"][0][0] == "Potere fonoisola nte"
    assert doc["_interno"]["parole_unite"] == [{"id": tab["id"], "da": "fonoisola nte", "a": "fonoisolante"}]


def test_richiamo_orfano():
    rx = re.compile(carica()["normattiva"]["richiamo_orfano"])
    m = rx.search("considerata un rischio corrispondente. (12)")
    assert m and m.group(1) == "12"
    assert rx.search("entro (30) giorni") is None
    assert rx.search("di cui al comma 2 (12) e") is None
