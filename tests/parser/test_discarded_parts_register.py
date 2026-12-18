"""Tests for `parser.lettori.akn`, `parser.struttura`, `parser.vigenza`."""

from parser.lettori.akn import pulisci
from parser.struttura import Costruttore, registra_scarto, registra_spostamento
from parser.vigenza import _pota_spostati, _testi_usciti


def test_scarta_testo_vuoto_e_dove_uniforme():
    b = Costruttore("x")
    b.scarta("all-XXI/pagina-3", "  testatina  ", "edizione", "d1")
    b.scarta("art-2", "   ", "niente", "d2")
    b.scarta("x/art-3", "(4)", "richiamo", "d3")
    assert b.interno["scartato"] == [
        {"dove": "x/all-21/pagina-3", "testo": "testatina", "motivo": "edizione", "dettaglio": "d1"},
        {"dove": "x/art-3", "testo": "(4)", "motivo": "richiamo", "dettaglio": "d3"},
    ]


def test_registra_scarto_senza_costruttore():
    interno = {}
    registra_scarto(interno, "x", "x/all-C", "segnaposto", "D1", "dettaglio")
    assert interno["scartato"] == [{"dove": "x/all-c", "testo": "segnaposto", "motivo": "D1", "dettaglio": "dettaglio"}]


def test_spostato_separato_dallo_scartato():
    interno = {}
    registra_spostamento(interno, "x", "art-4", " Obblighi dei datori di lavoro. ", "rubrica dal capo")
    assert interno == {
        "spostato": [{"dove": "x/art-4", "testo": "Obblighi dei datori di lavoro.", "motivo": "rubrica dal capo"}]
    }


def _nodo(rubrica, *testi):
    return {
        "id": "x/art-1",
        "tipo": "articolo",
        "num": "1",
        "rubrica": rubrica,
        "figli": [
            {"id": "x/art-1/co-%d" % k, "tipo": "comma", "num": str(k), "testo": t, "figli": []}
            for k, t in enumerate(testi, 1)
        ],
    }


def test_testi_usciti_solo_quelli_che_escono():
    prima = _nodo("Rubrica.", "((ARTICOLO ABROGATO DAL D.LGS. 9 APRILE 2008, N. 81))")
    dopo = _nodo("Rubrica.", "1. Testo del giorno prima.")
    assert _testi_usciti(prima, dopo) == ["((ARTICOLO ABROGATO DAL D.LGS. 9 APRILE 2008, N. 81))"]


def test_pota_spostati():
    interno = {
        "spostato": [
            {"dove": "x/art-1", "testo": "Rubrica del capo.", "motivo": "m"},
            {"dove": "x/art-2", "testo": "Altra.", "motivo": "m"},
        ]
    }
    _pota_spostati(interno, "x/art-1", _nodo("Rubrica.", "1. Testo."))
    assert [s["dove"] for s in interno["spostato"]] == ["x/art-2"]
    interno = {"spostato": [{"dove": "x/art-1", "testo": "Rubrica.", "motivo": "m"}]}
    _pota_spostati(interno, "x/art-1", _nodo(" Rubrica. ", "1. Testo."))
    assert len(interno["spostato"]) == 1
    interno = {}
    _pota_spostati(interno, "x/art-1", _nodo("Rubrica.", "1. Testo."))
    assert interno == {}


def test_pulisci_restituisce_i_richiami_tolti():
    tolti = []
    assert pulisci("il datore di lavoro (3) provvede.", {"3"}, tolti) == "il datore di lavoro provvede."
    assert tolti == ["(3)"]
    assert pulisci("il datore di lavoro (3) provvede.", {"3"}) == "il datore di lavoro provvede."
    tolti = []
    assert pulisci("entro (30) giorni", {"3"}, tolti) == "entro (30) giorni" and tolti == []


def test_pota_spostati_a_meno_degli_accenti():
    interno = {"spostato": [{"dove": "x/art-1", "testo": "Limiti di velocita' dei mezzi.", "motivo": "m"}]}
    _pota_spostati(interno, "x/art-1", _nodo("Limiti di velocità dei mezzi.", "1. Testo."))
    assert len(interno["spostato"]) == 1
    interno = {"spostato": [{"dove": "x/art-1", "testo": "-", "motivo": "m"}]}
    _pota_spostati(interno, "x/art-1", _nodo("*", "1. Testo."))
    assert interno["spostato"] == []
