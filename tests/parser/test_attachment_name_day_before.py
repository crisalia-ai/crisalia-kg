"""Tests for `parser.vigenza`."""

from parser.vigenza import _registro_del_giorno_prima


def _interno(prov):
    return {"provenienza": dict(prov), "dubbi": []}


def test_il_nome_dell_attachment_del_file_corrente_resta():
    corrente = _interno({"x/all-3": {"nome": "Allegatom III"}, "x/all-4": {"nome": "Allegato IV"}})
    prima = _interno({"x/all-3": {"nome": "Allegato III"}})
    _registro_del_giorno_prima(prima, corrente, "x/all-3")
    assert corrente["provenienza"]["x/all-3"] == {"nome": "Allegatom III"}
    assert corrente["provenienza"]["x/all-4"] == {"nome": "Allegato IV"}


def test_la_provenienza_del_giorno_prima_vale_negli_altri_casi():
    corrente = _interno({"x/art-9": {"eId": "art_9"}, "x/art-9/co-1": {"eId": "art_9__para_1"}})
    prima = _interno(
        {
            "x/art-9": {"eId": "art_9x"},
            "x/art-9/co-1": {"eId": "art_9__para_1"},
            "x/art-9/co-2": {"eId": "art_9__para_2"},
        }
    )
    _registro_del_giorno_prima(prima, corrente, "x/art-9")
    assert corrente["provenienza"]["x/art-9"] == {"eId": "art_9x"}
    assert corrente["provenienza"]["x/art-9/co-2"] == {"eId": "art_9__para_2"}
