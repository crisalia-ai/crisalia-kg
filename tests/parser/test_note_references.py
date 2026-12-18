"""Tests for `parser.lettori.akn`."""

import xml.etree.ElementTree as ET

from parser.lettori.akn import LettoreAKN

A = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"


class _B:
    def __init__(self):
        self.interno = {}

    def scarta(self, dove, testo, motivo, dettaglio):
        self.interno.setdefault("scartato", []).append({"dove": "x/" + dove, "testo": testo, "motivo": motivo})


def _lettore():
    lt = LettoreAKN.__new__(LettoreAKN)
    lt.b = _B()
    lt._richiami_da_precisare = []
    return lt


def test_stessa_riga_in_due_commi_va_a_un_comma_ciascuno():
    art = ET.fromstring(
        '<article xmlns="%s" eId="art_12"><num>Art. 12</num>'
        '<paragraph eId="art_12__para_2"><num>2.</num><content><p>((COMMA ABROGATO DAL D.LGS. 26 MARZO 2001, '
        "N. 151)). ((2))</p></content></paragraph>"
        '<paragraph eId="art_12__para_3"><num>3.</num><content><p>((COMMA ABROGATO DAL D.LGS. 26 MARZO 2001, '
        "N. 151)). ((2))</p></content></paragraph>"
        "</article>" % A
    )
    lt = _lettore()
    riga = "((COMMA ABROGATO DAL D.LGS. 26 MARZO 2001, N. 151)). ((2))"
    lt._pulita(riga, {"2"}, "art-12", art)
    lt._pulita(riga, {"2"}, "art-12", art)
    doc = {
        "_interno": dict(
            lt.b.interno,
            provenienza={"x/art-12/co-2": {"eId": "art_12__para_2"}, "x/art-12/co-3": {"eId": "art_12__para_3"}},
        )
    }
    lt._precisa_richiami(doc)
    assert [s["dove"] for s in doc["_interno"]["scartato"]] == ["x/art-12/co-2", "x/art-12/co-3"]
    assert "richiami_sull_articolo" not in doc["_interno"]


def test_capoverso_senza_eid_con_il_solo_richiamo_va_sull_articolo():
    art = ET.fromstring(
        '<article xmlns="%s" eId="art_51"><num>Art. 51</num>'
        '<paragraph eId="art_51__para_1-bis"><num>1-bis.</num><content><p>Il divieto e\' esteso.</p></content></paragra'
        "ph>"
        "<paragraph><content><p>((20))</p></content></paragraph>"
        '<paragraph eId="art_51__para_2"><num>2.</num><content><p>Gli esercizi.</p></content></paragraph>'
        "</article>" % A
    )
    lt = _lettore()
    lt._pulita("((20))", {"20"}, "art-51/co-1-bis", art)
    doc = {
        "_interno": dict(
            lt.b.interno,
            provenienza={
                "x/art-51": {"eId": "art_51"},
                "x/art-51/co-1-bis": {"eId": "art_51__para_1-bis"},
                "x/art-51/co-2": {"eId": "art_51__para_2"},
            },
        )
    }
    lt._precisa_richiami(doc)
    assert doc["_interno"]["scartato"][0]["dove"] == "x/art-51"
    assert doc["_interno"]["richiami_sull_articolo"] == 1


def test_riga_in_due_elementi_letta_una_volta_resta_sul_primo():
    art = ET.fromstring(
        '<article xmlns="%s" eId="art_9"><num>Art. 9</num>'
        '<paragraph eId="art_9__para_1"><num>1.</num><content><p>uguale (3)</p></content></paragraph>'
        '<paragraph eId="art_9__para_2"><num>2.</num><content><p>uguale (3)</p></content></paragraph>'
        "</article>" % A
    )
    lt = _lettore()
    lt._pulita("uguale (3)", {"3"}, "art-9/co-1", art)
    doc = {
        "_interno": dict(
            lt.b.interno,
            provenienza={"x/art-9/co-1": {"eId": "art_9__para_1"}, "x/art-9/co-2": {"eId": "art_9__para_2"}},
        )
    }
    lt._precisa_richiami(doc)
    assert doc["_interno"]["scartato"][0]["dove"] == "x/art-9/co-1"


def test_inserto_con_lo_stesso_testo_della_riga_non_e_un_elemento_candidato():
    art = ET.fromstring(
        '<article xmlns="%s" eId="art_51"><num>Art. 51</num>'
        '<paragraph eId="art_51__para_1-bis"><num>1-bis.</num><content><p>Il divieto e\' esteso '
        '<ins eId="ins_26">((alle aree))</ins>. <ins eId="ins_27">((20))</ins></p></content></paragraph>'
        "<paragraph><content><p>((20))</p></content></paragraph>"
        "</article>" % A
    )
    lt = _lettore()
    lt._pulita("Il divieto e' esteso ((alle aree)). ((20))", {"20"}, "art-51", art)
    lt._pulita("((20))", {"20"}, "art-51", art)
    doc = {
        "_interno": dict(
            lt.b.interno,
            provenienza={"x/art-51": {"eId": "art_51"}, "x/art-51/co-1-bis": {"eId": "art_51__para_1-bis"}},
        )
    }
    lt._precisa_richiami(doc)
    assert [s["dove"] for s in doc["_interno"]["scartato"]] == ["x/art-51/co-1-bis", "x/art-51"]
