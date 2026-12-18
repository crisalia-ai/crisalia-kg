"""Tests for `parser.schema`, `parser.lettori`, `parser.struttura`."""

import xml.etree.ElementTree as ET

import pytest

from parser import schema
from parser.lettori import akn
from parser.struttura import Costruttore

AVVISO = "Parte di provvedimento in formato grafico"
LUNGO = "Testo dell'allegato che prosegue con molte parole. " * 4


def _att(nome, testo, k):
    righe = "".join("<p>%s</p>" % t for t in testo)
    return (
        '<attachment><doc name="%s"><meta><identification><FRBRWork><FRBRthis value="/akn/x/!main/annesso_%d"/></FRBRWo'
        "rk>"
        '<FRBRExpression><FRBRdate date="2026-01-01"/></FRBRExpression></identification></meta>'
        "<mainBody><paragraph><content>%s</content></paragraph></mainBody></doc></attachment>" % (nome, k, righe)
    )


def _leggi(attachments):
    xml = (
        '<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act><attachments>%s</attachments></act><'
        "/akomaNtoso>" % "".join(_att(n, t, k) for k, (n, t) in enumerate(attachments, 1))
    )
    root = ET.fromstring(xml)

    class V:
        data_espressione = "2026-01-01"

        def inseriti(self):
            return []

    L = object.__new__(akn.LettoreAKN)
    L.atto = {"id": "x"}
    L.b = Costruttore("x")
    L.scelti = None
    L.sorgente, L.sorgente_scartata = [], []
    L.corrente = V()
    L.vigenza_richiesta = None
    L._allegati(root)
    return L


def _nums(L):
    return [a["num"] for a in L.b.allegati]


def test_allegato_solo_titolo_e_segnaposto_grafico_ha_contenuto_grafico():
    L = _leggi(
        [
            ("Allegato 1", ["Allegato 1", LUNGO]),
            ("Prospetto", ["Prospetto di copertura", AVVISO]),
            ("Tabella", ["Tabella E", "Titolo della tabella", AVVISO]),
        ]
    )
    assert [a.get("contenuto_grafico") for a in L.b.allegati] == [None, True, True]


def test_con_testo_lungo_o_senza_segnaposto_non_e_a_contenuto_grafico():
    L = _leggi(
        [
            ("Allegato 1", ["Allegato 1", LUNGO]),
            ("Prospetto", ["Prospetto", LUNGO * 3, AVVISO]),
            ("Bilancio", ["Bilancio", "righe di testo normali"]),
        ]
    )
    assert [a.get("contenuto_grafico") for a in L.b.allegati] == [None, None, None]


def test_un_allegato_numerato_solo_segnaposto_resta_come_prima():
    L = _leggi(
        [
            ("Allegato 1", ["Allegato 1", "Titolo", AVVISO]),
            ("Allegato 2", ["Allegato 2", LUNGO]),
            ("Prospetto", ["Prospetto", AVVISO]),
        ]
    )
    assert [a.get("contenuto_grafico") for a in L.b.allegati] == [None, None, True]


def test_i_nomi_con_etichetta_gia_riconosciuti_prima_di_d4_non_si_marcano():
    L = _leggi([("Allegato 1", ["Allegato 1", LUNGO]), ("Elenco n. 2", ["Elenco n. 2", "Titolo", AVVISO])])
    assert [a.get("contenuto_grafico") for a in L.b.allegati] == [None, None]
