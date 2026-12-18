"""Tests for `parser.lettori`, `parser.struttura`."""

import xml.etree.ElementTree as ET

from parser.lettori import akn
from parser.struttura import Costruttore

A = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"


class _Versione:
    data_espressione = "2026-11-27"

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


def test_allegato_con_trattino_e_numero_romano_letto():
    L = _lettore()
    L._allegati(
        _allegati(
            [
                ("Allegato-I", "DISPOSIZIONI TRANSITORIE E FINALI I Con l'entrata in vigore"),
                ("Allegato-II", "II Se alla data della elezione"),
                ("Allegato-XV", "XV Con l'entrata in vigore della Costituzione"),
            ]
        )
    )
    assert [a["num"] for a in L.b.allegati] == ["I", "II", "XV"]
    assert not [s for s in L.b.interno.get("scartato", []) if s["motivo"] == "attachment_non_letto"]
    assert any("correzione 7" in " ".join(str(v) for v in d.values()) for d in L.b.interno["dubbi"])


def test_nome_con_numero_riconosce_il_trattino():
    att = _allegati([("Allegato-XVIII", "XVIII La presente Costituzione")]).find(".//{%s}attachment" % A)
    assert akn.LettoreAKN._nome_con_numero(att)


def test_regola_non_tocca_gli_altri_nomi():
    f = akn.LettoreAKN._nome_trattino
    assert f("Allegato-I") == "Allegato I"
    assert f("Allegato - 3A") == "Allegato 3A"
    assert f("Allegato XIX-articolo 8") == "Allegato XIX-articolo 8"
    assert f("Allegato-Tabella") == "Allegato-Tabella"
    assert f("Quadri generali") == "Quadri generali"
