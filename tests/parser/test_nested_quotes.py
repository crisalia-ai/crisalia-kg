"""Tests for `parser.struttura`."""

from parser.struttura import Costruttore

AP, CH = '"“«', '"”»'


def test_virgolette_dritte_di_chiusura_attaccate():
    t = (
        "\"1. Le attivita' sono sostenute dal FAR. Al FAR affluiscono gli stanziamenti iscritti all'unita' "
        'previsionale di base 4.2.1.2. "Ricerca applicata"".'
    )
    fine, prof = Costruttore._scorri(t, 1, 0, AP, CH)
    assert fine == t.rindex(chr(34)) + 1 and prof == 0


def test_virgolette_dritte_di_chiusura_attaccate_con_testo_dopo():
    t = 'le parole "a "bb"" sono sostituite'
    fine, prof = Costruttore._scorri(t, t.index('"') + 1, 0, AP, CH)
    assert fine == t.index('""') + 2 and prof == 0


def test_citazione_semplice_non_cambia():
    t = 'le parole "alfa" sono sostituite da "beta".'
    fine, _ = Costruttore._scorri(t, t.index('"') + 1, 0, AP, CH)
    assert fine == t.index('alfa"') + 5


def test_novella_con_citazione_annidata_si_chiude_nell_articolo():
    b = Costruttore("x")
    b.apri_articolo("105", "Art. 105.")
    b.comma_(
        "1",
        "1.",
        "L'articolo 2 è sostituito dal seguente: \"1. Le attivita' sono sostenute dal FAR. "
        'Si veda la voce "Ricerca applicata"".',
    )
    b.comma_("2", "2.", "Altro comma dell'atto.")
    doc = b.documento(
        {"tipo": "legge", "numero": 1, "anno": 2000, "data": "2000-01-01", "titolo": "Prova"},
        {"scelta": "akn"},
        {"tipo": "completo"},
    )
    ids = [n["id"] for n in doc["partizioni"][0]["figli"]]
    assert ids == ["x/art-105/co-1", "x/art-105/co-2"]
    assert doc["partizioni"][0]["figli"][0]["figli"][0]["tipo"] == "novella"
