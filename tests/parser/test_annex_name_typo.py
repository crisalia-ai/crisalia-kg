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
    return L


def _allegati(coppie):
    att = "".join(
        '<attachment><doc name="%s"><mainBody><p>%s</p></mainBody></doc></attachment>' % (n, t) for n, t in coppie
    )
    return ET.fromstring('<akomaNtoso xmlns="%s"><act><attachments>%s</attachments></act></akomaNtoso>' % (A, att))


def test_nome_con_errore_di_battitura_letto_dall_intestazione():
    L = _lettore()
    L._allegati(
        _allegati(
            [
                ("Allegato II", "Allegato II ((PROVVEDIMENTO ABROGATO))"),
                ("Allegatom III", "Allegato III ((PROVVEDIMENTO ABROGATO))"),
                ("Allegato IV", "Allegato IV ((PROVVEDIMENTO ABROGATO))"),
            ]
        )
    )
    assert [a["num"] for a in L.b.allegati] == ["II", "III", "IV"]
    assert not [s for s in L.b.interno.get("scartato", []) if s["motivo"] == "attachment_non_letto"]
    assert any("Allegatom III" in d["cosa"] for d in L.b.interno["dubbi"])


def test_attachment_senza_intestazione_di_allegato_in_un_atto_senza_numerati_resta_non_letto():
    L = _lettore()
    L._allegati(_allegati([("Quadri generali", "QUADRI GENERALI RIASSUNTIVI")]))
    assert [a["num"] for a in L.b.allegati] == []
    assert [s["motivo"] for s in L.b.interno["scartato"]] == ["attachment_non_letto"]
