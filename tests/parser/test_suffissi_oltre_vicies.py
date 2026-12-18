"""Tests for `parser.schema`, `parser.struttura`."""

from parser.schema import norm_num
from parser.struttura import successivo


def test_articolo_viciessemel_e_viciesbis():
    assert norm_num("articolo", "237-viciessemel") == "237-viciessemel"
    assert norm_num("articolo", "237-viciesbis") == "237-viciesbis"


def test_ordine_dopo_vicies():
    assert successivo("comma", "5-vicies", "5-viciessemel")
    assert successivo("comma", "5-viciessemel", "5-viciesbis")
    assert not successivo("comma", "5-vicies", "5-viciesbis")
