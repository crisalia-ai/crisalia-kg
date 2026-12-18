"""Tests for `parser.tabelle_caratteri`."""

from parser import tabelle_caratteri as T


def _riga(a, b):
    return "|" + a.center(10) + "|" + b.center(10) + "|"


RIGHE = [
    "=" * 23,
    _riga("Colonna 1", "Colonna 2"),
    "|" + "-" * 10 + "+" + "-" * 10 + "|",
    _riga("Sostanze", "Quantita"),
    "+" + "=" * 10 + "+" + "=" * 10 + "+",
    _riga("Cloro", "10"),
    "+" + "-" * 10 + "+" + "-" * 10 + "+",
    _riga("Bromo", "20"),
    "=" * 23,
]


def test_bordo_di_soli_uguali_con_intestazione_a_piu_livelli_si_ricostruisce():
    v = T.voci(RIGHE)
    tabelle = [x for x in v if x[0] == "tabella"]
    assert len(tabelle) == 1, [x[:2] for x in v]
    celle = tabelle[0][1]
    assert ["Cloro", "10"] in celle and ["Bromo", "20"] in celle
    assert not [x for x in v if x[0] == "non_tabella"]


def test_griglia_con_angoli_in_alto_non_cambia():
    righe = [
        "+" + "-" * 10 + "+" + "-" * 10 + "+",
        _riga("A", "B"),
        "+" + "-" * 10 + "+" + "-" * 10 + "+",
        _riga("1", "2"),
        "+" + "-" * 10 + "+" + "-" * 10 + "+",
    ]
    v = T.voci(righe)
    assert [x[1] for x in v if x[0] == "tabella"] == [[["A", "B"], ["1", "2"]]]
