"""Tests for `parser.lettori.akn`."""

from parser.lettori.akn import edizione_da_scartare


def _voce(righe_p1, righe_p2, figure=()):
    return {
        "pagine": [471, 472],
        "rubrica": "SEGNALE DI RISCHIO BIOLOGICO",
        "elementi": [{"tipo": "figura", "pagina": "471", "didascalia": d} for d in figure],
        "edizione_tolta": [{"pagina": 471, "righe": righe_p1}, {"pagina": 472, "righe": righe_p2}],
    }


def test_intestazione_della_prima_pagina_una_volta():
    v = _voce(
        ["ALLEGATO XLV", "SEGNALE DI RISCHIO BIOLOGICO", "Pagina 166", "ALLEGATO XLV"],
        ["ALLEGATO XLV", "SEGNALE DI RISCHIO BIOLOGICO"],
    )
    al = {"etichetta": "ALLEGATO XLV", "rubrica": "Segnale di rischio biologico"}
    assert edizione_da_scartare(v, al) == [
        (471, "Pagina 166"),
        (471, "ALLEGATO XLV"),
        (472, "ALLEGATO XLV"),
        (472, "SEGNALE DI RISCHIO BIOLOGICO"),
    ]


def test_didascalia_della_figura_della_prima_pagina():
    v = _voce(
        ["ALLEGATO XLV", "SEGNALE DI RISCHIO BIOLOGICO", "SEGNALE DI RISCHIO BIOLOGICO"],
        [],
        figure=["SEGNALE DI RISCHIO BIOLOGICO"],
    )
    al = {"etichetta": "ALLEGATO XLV", "rubrica": "Segnale di rischio biologico"}
    assert edizione_da_scartare(v, al) == []
