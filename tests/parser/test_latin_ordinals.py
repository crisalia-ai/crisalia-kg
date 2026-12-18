"""Tests for `parser.schema`, `parser.vigenza`."""

import pytest

from parser.schema import norm_num
from parser.vigenza import _togli_frammento

CASI = [
    ("Art. 79-bis-decies.", "79-bisdecies"),
    ("Art. 126-viciesquater.", "126-viciesquater"),
    ("Art. 126-viciesquinquies.", "126-viciesquinquies"),
    ("Art. 126-viciessexies.", "126-viciessexies"),
    ("Art. 33-viciessepties.", "33-viciessepties"),
    ("Art. 7-viciesquater.", "7-viciesquater"),
    ("Art. 14-viciesquinquies.", "14-viciesquinquies"),
    ("Art. 98-duodetricies.", "98-duodetricies"),
    ("Art. 98-undetricies.", "98-undetricies"),
    ("Art. 98-tricies.", "98-tricies"),
    ("Art. 9-tricies-semel.", "9-triciessemel"),
    ("Art. 33-triciessemel.", "33-triciessemel"),
    ("Art. 33-triciesbis.", "33-triciesbis"),
    ("Art. 33-triciester.", "33-triciester"),
    ("Art. 33-triciesquater.", "33-triciesquater"),
    ("Art. 33-triciesquinquies.", "33-triciesquinquies"),
    ("Art. 70-unvicies.", "70-unvicies"),
    ("Art. 70-duovicies.", "70-duovicies"),
    ("Art. 39-vicesbis.", "39-viciesbis"),
    ("Art. 39-vicester.", "39-viciester"),
    ("Art. 39-vicesquater.", "39-viciesquater"),
    ("Art. 39-vicesquinquies.", "39-viciesquinquies"),
    ("Art. 39-vicessexies.", "39-viciessexies"),
    ("Art. 39-vicessepties.", "39-viciessepties"),
]


@pytest.mark.parametrize("num,atteso", CASI)
def test_ordinali_oltre_vicies(num, atteso):
    assert norm_num("articolo", num) == atteso
    assert norm_num("articolo", atteso) == atteso


@pytest.mark.parametrize(
    "num,atteso",
    [
        ("Art. 3-bis.", "3-bis"),
        ("Art. 237-viciessemel.", "237-viciessemel"),
        ("Art. 5-vicies.", "5-vicies"),
        ("Art. 12-septies-decies.", "12-septiesdecies"),
        ("Art. 4-undevicies.", "4-undevicies"),
    ],
)
def test_forme_vecchie_invariate(num, atteso):
    assert norm_num("articolo", num) == atteso


@pytest.mark.parametrize(
    "num", ["Art. 5-viciesxyz.", "Art. 5-triciesfoo.", "Art. 5-viciesvicies.", "Art. 5-quadragies."]
)
def test_fuori_regola_resta_errore(num):
    with pytest.raises(ValueError):
        norm_num("articolo", num)


def test_togli_frammento_campo_gia_svuotato():
    assert _togli_frammento(None, "((PERIODO SOPPRESSO))") is None


def test_togli_frammento_due_voci_stesso_frammento():
    f = "((PERIODO SOPPRESSO DAL D.L. 31 AGOSTO 2016, N. 168))"
    testo = "%s %s" % (f, f)
    una = _togli_frammento(testo, f) or None
    assert una is None
    assert (_togli_frammento(una, f) or None) is None
    t2 = "Il comma resta. %s" % f
    assert _togli_frammento(_togli_frammento(t2, f), f) == _togli_frammento(t2, f)
