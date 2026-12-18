"""Tests for `parser.schema`."""

import pytest

from parser import schema, struttura

CASI = [
    ("articolo", "Art. 35.1.", "35-1"),
    ("articolo", "Art. 3.1", "3-1"),
    ("articolo", "Art. 60-bis.4-bis.", "60-bis-4-bis"),
    ("articolo", "Art. 12-A.", "12a"),
    ("articolo", "Art. 61-a.", "61a"),
    ("articolo", "Art. 67-a).", "67a"),
    ("articolo", "Art. 13-sex-decies.", "13-sexiesdecies"),
    ("articolo", "Art. 7-viciester.", "7-viciester"),
    ("articolo", "Art. 69-vicies-semel.", "69-viciessemel"),
    ("articolo", "Art. 39-vicessemel.", "39-viciessemel"),
    ("articolo", "Art. Art.-157.1.", "157-1"),
    ("articolo", "Art. Art.-79-noviesdecies.", "79-undevicies"),
    ("articolo", "Art. 171-octies-1.", "171-octies-1"),
    ("articolo", "Art. 8-quiqnuies.1.", "8-quinquies-1"),
    ("articolo", "Art. Disposizioni-transitorie.", "disposizioni-transitorie"),
    ("articolo", "Art. Disposizioni transitorie.", "disposizioni-transitorie"),
    ("comma", "2-bis-1", "2-bis-1"),
    ("comma", "2-quater-1", "2-quater-1"),
    ("comma", "2-1", "2-1"),
]


@pytest.mark.parametrize("tipo,etichetta,atteso", CASI)
def test_forma_composta_letta_e_stabile(tipo, etichetta, atteso):
    n = schema.norm_num(tipo, etichetta)
    assert n == atteso
    assert schema.norm_num(tipo, n) == n


@pytest.mark.parametrize(
    "tipo,etichetta,atteso",
    [
        ("articolo", "Art. 3-bis", "3-bis"),
        ("articolo", "Art. 7", "7"),
        ("articolo", "Art. 2197-ter.1", "2197-ter-1"),
        ("articolo", "Art. 941-septies-decies", "941-septiesdecies"),
        ("articolo", "Art. Disposizione transitoria.", "disposizione-transitoria"),
        ("comma", "3.1.", "3-1"),
        ("comma", "10-ter.1.", "10-ter-1"),
        ("comma", "1-bis", "1-bis"),
    ],
)
def test_i_numeri_di_sempre_non_cambiano(tipo, etichetta, atteso):
    assert schema.norm_num(tipo, etichetta) == atteso


@pytest.mark.parametrize(
    "etichetta",
    [
        "Art. Articolo transitorio",
        "Art. Disposizione finale",
        "Art. Articolo unico",
        "Art. Disposizioni finali.",
        "Art. 5-xyz.",
        "Art. -",
        "Art.",
    ],
)
def test_fuori_perimetro_resta_un_errore(etichetta):
    with pytest.raises(ValueError, match="non riconosciuto"):
        schema.norm_num("articolo", etichetta)


def test_solo_articolo_e_comma():
    with pytest.raises(ValueError):
        schema.norm_num("lettera", "a-1")
    with pytest.raises(ValueError):
        schema.norm_num("capo", "35.1")


def test_le_intestazioni_nel_testo_non_cambiano():
    for riga, num in [("Art. 7-viciester. Testo", "7"), ("Art. 35.1. Testo", "35"), ("Art. 12-A. Testo", "12")]:
        r = struttura.articolo(riga)
        assert r is None or r[1] == num
