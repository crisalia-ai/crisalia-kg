"""Tests for `parser.lettori`, `parser.struttura`."""

import xml.etree.ElementTree as ET

from parser.lettori import akn
from parser.struttura import Costruttore

A = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"


class _Versione:
    data_espressione = "2026-10-03"

    def inseriti(self):
        return []


def _lettore():
    L = object.__new__(akn.LettoreAKN)
    L.atto = {"id": "x"}
    L.b = Costruttore("x")
    L.scelti = None
    L.sorgente, L.sorgente_scartata = [], []
    L.corrente = _Versione()
    L.vigenza_richiesta = None
    L._richiami_da_precisare = []
    return L


def _allegati(coppie):
    att = "".join(
        '<attachment><doc name="%s"><mainBody><p>%s</p></mainBody></doc></attachment>' % (n, t) for n, t in coppie
    )
    return ET.fromstring('<akomaNtoso xmlns="%s"><act><attachments>%s</attachments></act></akomaNtoso>' % (A, att))


def _richiamo(L, dove="x/art-2", testo="((8))"):
    L.b.scarta(dove, testo, "apparato_normattiva", "richiamo alle note AGGIORNAMENTO di Normattiva")
    voce = L.b.interno["scartato"][-1]
    L._richiami_da_precisare.append((voce, [["art_2__para_1"]], "Testo del comma."))
    return voce


def _forza_riletta(L, monkeypatch):
    chiamate = []

    def una_volta(root, forza_numerati=False):
        chiamate.append(forza_numerati)
        if not forza_numerati:
            L.b.scarta("x/all-unico", "((1))", "apparato_normattiva", "richiamo nella prima lettura degli allegati")
            raise akn.AllegatoSenzaNumeroAccantoANumerati("x: prova")

    monkeypatch.setattr(L, "_allegati_una_volta", una_volta)
    return chiamate


def test_dopo_la_riletta_degli_allegati_le_voci_da_precisare_sono_in_scartato(monkeypatch):
    L = _lettore()
    _richiamo(L)
    _richiamo(L, testo="((9))")
    chiamate = _forza_riletta(L, monkeypatch)
    L._allegati(_allegati([("Allegato", "Allegato Elenco generale.")]))
    assert chiamate == [False, True]
    assert any("riletti gli allegati" in d["cosa"] for d in L.b.interno["dubbi"])
    assert len(L._richiami_da_precisare) == 2
    for voce, _, _ in L._richiami_da_precisare:
        assert any(x is voce for x in L.b.interno["scartato"])
    assert [v["testo"] for v, _, _ in L._richiami_da_precisare] == ["((8))", "((9))"]
    assert [v["testo"] for v in L.b.interno["scartato"]] == ["((8))", "((9))"]


def test_senza_riletta_le_voci_restano_quelle_di_prima():
    L = _lettore()
    voce = _richiamo(L)
    L._allegati(_allegati([("Allegato A", "Allegato A Testo a."), ("Allegato B", "Allegato B Testo b.")]))
    assert L._richiami_da_precisare[0][0] is voce
    assert any(x is voce for x in L.b.interno["scartato"])
