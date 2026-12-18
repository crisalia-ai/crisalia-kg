"""Tests for `parser.config`, `parser.schema`."""

import pytest

from parser.config import carica, stesso_atto
from parser.schema import norm_num


def test_626_nessuna_lacuna_dichiarata():
    casi = carica()["lacune_da_atto_modificante"]["casi"]
    assert isinstance(casi, list)
    for atto in ("dlgs-1994-626", "dlgs-1994-09-19"):
        assert not [c for c in casi if stesso_atto(c["atto"], atto)]


def test_626_non_piu_fra_gli_atti_k_dichiarati():
    from parser.config import RADICE

    righe = (RADICE / "configs" / "declared_unreadable_acts.tsv").read_text(encoding="utf-8").split("\n")
    assert not [r for r in righe if r.split("\t")[0] in ("dlgs-1994-626", "dlgs-1994-09-19")]


def test_lacune_nessuna_seconda_fonte_gazzetta_o_ocr():
    for c in carica()["lacune_da_atto_modificante"]["casi"]:
        sf = c["seconda_fonte"]
        assert sf["radice"] != "gazzetta_pdf" and sf["lettura"] != "ocr"


def test_626_alias_del_catalogo():
    alias = carica()["alias_atti"]
    if "dlgs-1994-09-19" in alias:
        assert stesso_atto("dlgs-1994-626", "dlgs-1994-09-19")


@pytest.mark.parametrize("num,atteso", [("46 a)", "46a"), ("46-a)", "46a"), ("34 a)", "34a"), ("101 l)", "101l")])
def test_895_articoli_con_lettera(num, atteso):
    assert norm_num("articolo", num) == atteso


def test_dup_riconosce_le_proprie_uscite():
    assert norm_num("articolo", "46 a)~2") == "46a-dup2"
    assert norm_num("articolo", "46a-dup2") == "46a-dup2"
