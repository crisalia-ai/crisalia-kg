"""Tests for `parser.config`."""

import re

import pytest

from parser.config import carica


def _rx():
    return re.compile(carica()["aggiungi"]["gazzetta"]["allegato"])


@pytest.mark.parametrize(
    "riga,num",
    [
        ("Allegato A", "A"),
        ("ALLEGATO B", "B"),
        ("Allegato I", "I"),
        ("Allegato 3", "3"),
        ("Allegato XIV-bis", "XIV-bis"),
    ],
)
def test_intestazione_di_allegato_con_lettera_o_numero(riga, num):
    m = _rx().match(riga)
    assert m is not None and m.group(1) == num


def test_una_riga_di_testo_non_e_un_allegato():
    assert _rx().match("Allegato alla presente legge") is None
    assert _rx().match("Allegati A e B") is None
