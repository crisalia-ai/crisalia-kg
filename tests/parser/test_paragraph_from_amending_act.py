"""Tests for `parser.config`, `parser.lettori.akn`."""

import hashlib

from parser.config import carica, percorso
from parser.lettori.akn import citazione


def test_citazione():
    t = (
        "All'articolo 8, comma 1, del decreto legislativo n. 494 del 1996 l'alinea e' sostituito dal seguente: "
        '"1. I datori di lavoro delle imprese esecutrici … curano, ciascuno per la parte di competenza, in '
        'particolare:".'
    )
    assert citazione(t).startswith("1. I datori di lavoro")
    assert citazione(t).endswith("in particolare:")
    assert citazione("nessuna citazione qui") is None


def test_voci_con_file_e_sha256():
    for voce in carica()["testo_da_atto_modificante"]:
        f = percorso("akn_cache") / voce["alinea"]["file"]
        assert set(voce) >= {"atto", "articolo", "comma", "alinea", "lettere", "prova"}
        if f.exists():
            assert hashlib.sha256(f.read_bytes()).hexdigest() == voce["alinea"]["sha256"]
