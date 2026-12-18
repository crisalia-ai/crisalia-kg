"""Tests for `parser.lettori`, `parser.schema`, `parser.struttura`."""

import xml.etree.ElementTree as ET

from parser.lettori import akn
from parser.schema import norm_num
from parser.struttura import Costruttore

A = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
ESTREMI = {"tipo": "legge", "numero": 1, "anno": 2018, "data": "2018-01-01", "titolo": "Prova"}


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


def test_allegato_senza_numero_accanto_a_numerati_prende_senza_numero_1():
    L = _lettore()
    L._allegati(
        _allegati(
            [
                ("Allegato", "Allegato Elenco generale."),
                ("Allegato B", "Allegato B Testo b."),
                ("Allegato C", "Allegato C Testo c."),
            ]
        )
    )
    assert [a["num"] for a in L.b.allegati] == ["senza-numero-1", "B", "C"]
    assert any("senza-numero-1" in d["cosa"] and "D4" in d["cosa"] for d in L.b.interno["dubbi"])
    assert (
        L.b.allegati[0]["_prov"] == {"nome": "Allegato"} or L.b.allegati[0].get("_prov", {}).get("nome") == "Allegato"
    )


def test_l_id_e_valido_nel_documento():
    L = _lettore()
    L._allegati(_allegati([("Allegato 1", "Allegato 1 Testo."), ("Allegato", "Allegato Testo senza numero.")]))
    doc = L.b.documento(ESTREMI, {"scelta": "akn"}, {"tipo": "completo"})
    assert [a["id"] for a in doc["allegati"]] == ["x/all-1", "x/all-senza-numero-1"]


def test_piu_allegati_senza_numero_seguono_l_ordine_del_testo():
    L = _lettore()
    L._allegati(
        _allegati(
            [
                ("Allegato 1", "Allegato 1 Uno."),
                ("Allegato", "Allegato Primo senza numero."),
                ("Elenco", "Elenco secondo senza numero."),
                ("Allegato 2", "Allegato 2 Due."),
                ("Allegato", "Allegato Terzo senza numero."),
            ]
        )
    )
    assert [a["num"] for a in L.b.allegati] == ["1", "senza-numero-1", "senza-numero-2", "2", "senza-numero-3"]


def test_senza_allegati_numerati_resta_l_allegato_unico():
    L = _lettore()
    L._allegati(_allegati([("Allegato", "Allegato Solo.")]))
    assert [a["num"] for a in L.b.allegati] == ["unico"]


def test_norm_num_riconosce_senza_numero():
    assert norm_num("allegato", "senza-numero-12") == "senza-numero-12"


def test_attachment_con_un_nome_non_riconosciuto_accanto_a_numerati_non_si_scarta():
    L = _lettore()
    L._allegati(
        _allegati(
            [
                ("Allegati-Allegato 1", "Allegato 1 Uno."),
                ("Tabelle", "TABELLA 1"),
                ("Quadri generali", "QUADRI GENERALI RIASSUNTIVI"),
            ]
        )
    )
    assert [a["num"] for a in L.b.allegati] == ["1", "senza-numero-1", "senza-numero-2"]
    assert not L.b.interno.get("scartato")


def test_attachment_con_un_nome_non_riconosciuto_in_un_atto_senza_numerati_resta_non_letto():
    L = _lettore()
    L._allegati(_allegati([("Quadri generali", "QUADRI GENERALI RIASSUNTIVI")]))
    assert [s["motivo"] for s in L.b.interno["scartato"]] == ["attachment_non_letto"]
