"""Tests for `parser.config`."""

import re

from parser.config import carica


def test_nomi():
    rx = carica()["normattiva"]["allegato_altro_nome"]
    assert re.match(rx, "Tabella A").group(1) == "A"
    assert re.match(rx, "Tabella").group(1) is None
    assert re.match(rx, "Elenco n. 1").group(1) == "1"
    assert re.match(rx, "Tabelle-Tabella 1") is None and re.match(rx, "Modelli") is None


def test_intestazioni():
    rx = carica()["normattiva"]["intestazione_altro_nome"]
    for r in ("ALLEGATO", " TABELLA A ", "Elenco n. 1"):
        assert re.match(rx, r)
    assert not re.match(rx, "TABELLA DELLE LAVORAZIONI PER LE QUALI VIGE")


def test_tabella_soppressa_e_un_segnaposto():
    rx = carica()["abrogazione"]["segnaposto_partizione"]
    assert re.fullmatch(rx, "((TABELLA SOPPRESSA DAL D.LGS. 14 AGOSTO 1996, N. 493))")
    assert not re.fullmatch(rx, "TABELLA DELLE LAVORAZIONI PER LE QUALI VIGE")
