"""Tests for `parser.lettori`, `parser.struttura`."""

import re
import xml.etree.ElementTree as ET

from parser.lettori import akn
from parser.struttura import Costruttore

A = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"


class _V:
    data_espressione = "2026-10-03"

    def inseriti(self):
        return []


def _lettore(profilo):
    L = object.__new__(akn.LettoreAKN)
    L.atto = {"id": "x"}
    if profilo:
        L.atto["profilo_ricerca"] = "attachment_articolo"
    L.b = Costruttore("x")
    L.scelti = None
    L.sorgente, L.sorgente_scartata = [], []
    L.corrente = _V()
    L.vigenza_richiesta = None
    return L


def _radice():
    nomi = ["Preleggi-art. 1", "Preleggi-art. 2", "Libro primo-art. 1", "Libro primo-art. 2 bis"]
    att = "".join(
        '<attachment><doc name="%s"><mainBody><paragraph><content><p>Art. N.\n Testo di %s.</p></content></paragraph></'
        "mainBody></doc></attachment>" % (n, n)
        for n in nomi
    )
    return ET.fromstring('<akomaNtoso xmlns="%s"><act><attachments>%s</attachments></act></akomaNtoso>' % (A, att))


def _scartati(L):
    return [x for x in L.b.interno.get("scartato", [])] if isinstance(L.b.interno, dict) else []


def _alberi(L):
    return L.b.radice


def test_senza_profilo_gli_attachment_restano_non_letti_come_a_5c2c54e():
    L = _lettore(False)
    L._allegati(_radice())
    assert L.b.radice == [] and L.b.allegati == []
    assert L.sorgente == []
    assert len(L.b.interno.get("scartato", [])) == 4


def test_con_il_profilo_ogni_attachment_e_un_articolo_sotto_la_sua_sezione():
    L = _lettore(True)
    L._allegati(_radice())
    assert [a["num"] for a in L.b.allegati] == ["1", "2"]
    assert [[f["num"] for f in a["figli"] if f["tipo"] == "articolo"] for a in L.b.allegati] == [
        ["1", "2"],
        ["1", "2-bis"],
    ]
    assert not L.b.interno.get("scartato")
    assert any("Testo di Libro primo-art. 2 bis." in t for t in L.sorgente)


def _una(nome, corpo):
    return ET.fromstring(
        '<akomaNtoso xmlns="%s"><act><attachments><attachment><doc name="%s"><mainBody><paragraph><content>'
        "<p>%s</p></content></paragraph></mainBody></doc></attachment></attachments></act></akomaNtoso>"
        % (A, nome, corpo)
    )


def test_a_capo_dentro_un_ref_non_spezza_la_riga():
    L = _lettore(True)
    L._allegati(
        _una(
            "Libro quinto-art. 5",
            "Art. 5. Testo. PERIODO SOPPRESSO DALLA <ref href='#a'>L. 24 NOVEMBRE 2000, N.\n340</ref>.",
        )
    )
    righe = [t for t in L.sorgente if "SOPPRESSO" in t]
    assert len(righe) == 1 and "N. 340" in re.sub(r"\s+", " ", righe[0])


def test_il_richiamo_di_nota_tolto_ha_il_dove_completo_dell_articolo():
    L = _lettore(True)
    tok = akn._NOTE_ATTO.set(frozenset({"45"}))
    try:
        L._allegati(
            _una("Libro primo-art. 45", "Art. 45. Domicilio. <ins eId='i8'>((45))</ins> Il minore ha il domicilio.")
        )
    finally:
        akn._NOTE_ATTO.reset(tok)
    sc = [x for x in L.b.interno.get("scartato", []) if x["motivo"] == "apparato_normattiva"]
    assert [(x["dove"], x["testo"]) for x in sc] == [("x/all-1/art-45", "((45))")]


def test_il_richiamo_tolto_da_una_riga_e_del_paragrafo_di_quella_riga():
    L = _lettore(True)
    tok = akn._NOTE_ATTO.set(frozenset({"104"}))
    try:
        L._allegati(
            _una(
                "Libro primo-art. 156",
                "Art. 156.\nPrimo paragrafo abbastanza lungo.\nSecondo paragrafo che puo' fare il richiamo. "
                "(58) <ins eId='i1'>((104))</ins>\nTerzo paragrafo che segue.",
            )
        )
    finally:
        akn._NOTE_ATTO.reset(tok)
    sc = [x for x in L.b.interno.get("scartato", []) if x["motivo"] == "apparato_normattiva"]
    assert [x["dove"] for x in sc] == ["x/all-1/art-156"] and len(L._richiami_profilo) == 1
    art = {
        "id": "x/all-1/art-156",
        "tipo": "articolo",
        "figli": [
            {"id": "x/all-1/art-156/par-%d" % i, "tipo": "paragrafo", "testo": t_, "figli": []}
            for i, t_ in enumerate(
                [
                    "Art. 156.",
                    "Primo paragrafo abbastanza lungo.",
                    "Secondo paragrafo che può fare il richiamo. (58)",
                    "Terzo paragrafo che segue.",
                ],
                1,
            )
        ],
    }
    L._precisa_richiami_profilo({"partizioni": [], "allegati": [{"id": "x/all-1", "tipo": "allegato", "figli": [art]}]})
    assert [x["dove"] for x in sc] == ["x/all-1/art-156/par-3"]
