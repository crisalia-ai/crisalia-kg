"""Tests for `parser.struttura`."""

from parser.struttura import Costruttore

AP, CH = '"“«', '"”»'


def test_chiude_prima_del_punto_e_virgola():
    t = 'sono inserite le seguenti: ", fatto salvo quanto previsto, n. 2, " ;\nm) altro'
    k = t.index('"') + 1
    fine, prof = Costruttore._scorri(t, k, 0, AP, CH)
    assert fine == t.index('" ;') + 1 and prof == 0


def test_chiude_a_fine_riga():
    t = 'le seguenti: "alle imprese affidatarie, " \nn) altro'
    fine, _ = Costruttore._scorri(t, t.index('"') + 1, 0, AP, CH)
    assert fine == t.index('" ') + 1


def test_spazio_ai_lati_seguito_da_testo_non_conta():
    t = 'le parole: "a " b" fine'
    fine, _ = Costruttore._scorri(t, t.index('"') + 1, 0, AP, CH)
    assert fine == t.rindex('"') + 1
