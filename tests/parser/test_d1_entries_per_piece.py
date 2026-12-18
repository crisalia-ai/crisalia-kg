"""Tests for `parser.vigenza`, `parser.lettori`."""

from parser import vigenza


def test_testi_ed_etichette_per_pezzo():
    nodo = {
        "etichetta": "Art. 100.",
        "rubrica": "Schermi di difesa.",
        "testo": None,
        "figli": [{"etichetta": "1.", "testo": "((PROVVEDIMENTO ABROGATO))", "figli": []}],
    }
    assert vigenza._testi_ed_etichette(nodo) == ["Art. 100.", "Schermi di difesa.", "1.", "((PROVVEDIMENTO ABROGATO))"]


def test_etichetta_nuda_tolta_e_restituita():
    t, tolte = vigenza._senza_etichette_nude('a) prima;\nc)".')
    assert t == 'a) prima;".' and tolte == ["c)"]


def test_richiami_con_la_lettera():
    from parser.lettori import akn

    tolti = []
    assert akn.pulisci("del fabbricante. (1) ((1a))", {"1", "1a"}, tolti) == "del fabbricante."
    assert tolti == ["((1a))", "(1)"] or sorted(tolti) == ["((1a))", "(1)"]
    assert "1a" in akn.pulisci("del fabbricante. ((1a))", {"1"}, [])
    assert akn.RX_AGG_NOTA.findall("AGGIORNAMENTO (1a) AGGIORNAMENTO (3)") == ["1a", "3"]


def test_numero_inserito_in_una_cella_resta():
    from parser.lettori import akn

    assert akn.pulisci("((5))", set(), cella=True) == "5"
    assert akn.pulisci("((5))", set()) == ""
