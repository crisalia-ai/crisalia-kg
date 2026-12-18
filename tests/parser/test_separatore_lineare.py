"""Tests for `parser.config`, `parser.tabelle_caratteri`."""

import itertools
import re
import time

from parser.config import carica
from parser.tabelle_caratteri import _separatore, voci

VECCHIO = r"^[+|]?(?:[-=_]{3,}[+|]?)+$"


def test_stesse_righe_del_modello_di_prima():
    vecchio, nuovo = re.compile(VECCHIO), re.compile(carica()["tabelle_caratteri"]["separatore"])
    diverse = [
        s
        for n in range(9)
        for s in map("".join, itertools.product("-=_+|x", repeat=n))
        if (vecchio.fullmatch(s) is None) != (nuovo.fullmatch(s) is None)
    ]
    assert diverse == []


def test_fila_lunga_di_trattini_con_testo_in_coda_in_tempo_lineare():
    t = time.monotonic()
    assert not _separatore("-" * 48 + " x")
    assert not _separatore("=" * 400 + "|" + "-" * 400 + " (1)")
    assert _separatore("+" + "-" * 400 + "+" + "=" * 400 + "+")
    assert time.monotonic() - t < 0.5


def test_voci_con_fila_lunga_resta_testo():
    righe = ["-" * 60 + " x", "testo"]
    t = time.monotonic()
    out = voci(righe)
    assert time.monotonic() - t < 0.5
    assert [v[0] for v in out] == ["riga", "riga"]
