"""Tests for `parser.schema`, `parser.lettori`, `parser.struttura`."""

import json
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


def test_l_id_viene_dall_etichetta_del_nome_se_non_collide():
    L = _leggi(
        [
            ("Allegato 1", ["Allegato 1", LUNGO]),
            ("Tabelle-Tabella A", ["Tabella A", LUNGO]),
            ("Allegati-Tabella 1", ["Tabella 1", LUNGO]),
            ("Appendice 2", ["Appendice 2", LUNGO]),
            ("Prospetto", ["Prospetto", LUNGO]),
        ]
    )
    assert _nums(L) == ["1", "a", "senza-numero-1", "appendice-2", "senza-numero-2"]


def test_la_stessa_etichetta_data_a_due_attachment_non_si_assegna():
    L = _leggi(
        [
            ("Allegato 1", ["Allegato 1", LUNGO]),
            ("Tabelle-Tabella B", ["Tabella B", LUNGO]),
            ("Altro-Tabella B", ["Tabella B", LUNGO]),
        ]
    )
    assert _nums(L) == ["1", "senza-numero-1", "senza-numero-2"]


def test_senza_allegati_numerati_la_regola_non_si_applica():
    L = _leggi([("Tabelle-Tabella A", ["Tabella A", LUNGO])])
    assert _nums(L) == ["a"]


def test_id_appendice_e_valido_per_lo_schema():
    assert schema.norm_num("allegato", "appendice-2") == "appendice-2"
    assert schema.segmento("allegato", "appendice-2") == "all-appendice-2"


def test_etichetta_e_contenuto_grafico_insieme():
    L = _leggi(
        [("Allegato 1", ["Allegato 1", LUNGO]), ("Tabelle-Tabella E", ["Tabella E", "Titolo della tabella", AVVISO])]
    )
    assert _nums(L) == ["1", "e"] and L.b.allegati[1].get("contenuto_grafico") is True
