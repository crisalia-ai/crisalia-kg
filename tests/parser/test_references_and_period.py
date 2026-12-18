"""Tests for `parser.vigenza`, `parser.lettori.akn`."""

import xml.etree.ElementTree as ET

from parser import vigenza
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


RIGHE = [
    "Contro l'ordinanza gli interessati possono proporre opposizione entro trenta giorni. (28)",
    "Il termine e' di sessanta giorni se l'interessato risiede all'estero.",
    "Il ricorso deve contenere la dichiarazione di residenza nel comune dove ha sede il giudice. ((41))",
    "Quando e' stato nominato un procuratore, le notificazioni sono effettuate nei suoi confronti. (7)",
]


def _articolo():
    return ET.fromstring(
        '<article xmlns="%s" eId="art_22"><num>Art. 22</num><paragraph><content><p>%s</p></content>'
        "</paragraph></article>" % (A, "\n".join(RIGHE))
    )


def _doc():
    testi = [
        "Contro l'ordinanza gli interessati possono proporre opposizione entro trenta giorni.",
        "Il termine è di sessanta giorni se l'interessato risiede all'estero.",
        "Il ricorso deve contenere la dichiarazione di residenza nel comune dove ha sede il giudice.",
        "Quando è stato nominato un procuratore, le notificazioni sono effettuate nei suoi confronti.",
    ]
    figli = [
        {"tipo": "comma", "num": str(k + 1), "testo": t, "id": "x/art-22/co-%d" % (k + 1), "figli": []}
        for k, t in enumerate(testi)
    ]
    return {
        "partizioni": [{"tipo": "articolo", "num": "22", "id": "x/art-22", "figli": figli}],
        "_interno": {"provenienza": {"x/art-22": {"eId": "art_22"}}},
    }


def test_il_richiamo_va_al_comma_che_contiene_la_riga():
    lt = _lettore()
    art = _articolo()
    for r in RIGHE:
        lt._pulita(r, {"28", "41", "7"}, "art-22", art)
    doc = _doc()
    doc["_interno"]["scartato"] = lt.b.interno["scartato"]
    lt._precisa_richiami(doc)
    assert {s["testo"]: s["dove"] for s in doc["_interno"]["scartato"]} == {
        "(28)": "x/art-22/co-1",
        "((41))": "x/art-22/co-3",
        "(7)": "x/art-22/co-4",
    }
    assert "richiami_sull_articolo" not in doc["_interno"]


def test_riga_che_non_e_un_nodo_resta_sull_articolo():
    lt = _lettore()
    art = _articolo()
    lt._pulita(RIGHE[2], {"41"}, "art-22", art)
    doc = _doc()
    doc["partizioni"][0]["figli"][2]["testo"] = "Un altro testo."
    doc["_interno"]["scartato"] = lt.b.interno["scartato"]
    lt._precisa_richiami(doc)
    assert doc["_interno"]["scartato"][0]["dove"] == "x/art-22"
    assert doc["_interno"]["richiami_sull_articolo"] == 1


def test_il_periodo_confermato_abrogato_in_coda_a_un_comma_e_un_frammento():
    comma = {
        "id": "x/art-35/co-5",
        "tipo": "comma",
        "figli": [],
        "testo": "Si osservano, in ogni caso, gli articoli 13, 14 e 38 in quanto applicabili. IL D.LGS. 24 MARZO 2025, "
        "N. 33 HA CONFERMATO L'ABROGAZIONE DEL PRESENTE PERIODO.",
    }
    voci = vigenza.trova([comma])
    assert [v["tipo"] for v in voci] == ["frammento"]
    assert voci[0]["frammento"] == "IL D.LGS. 24 MARZO 2025, N. 33 HA CONFERMATO L'ABROGAZIONE DEL PRESENTE PERIODO."
    assert vigenza._togli_frammento(comma["testo"], voci[0]["frammento"]) == (
        "Si osservano, in ogni caso, gli articoli 13, 14 e 38 in quanto applicabili."
    )


def test_testo_normale_con_maiuscole_non_e_un_frammento():
    comma = {
        "id": "x/art-1/co-1",
        "tipo": "comma",
        "figli": [],
        "testo": "Si applica il D.LGS. 9 APRILE 2008, N. 81 come previsto. Il presente periodo resta.",
    }
    assert vigenza.trova([comma]) == []
