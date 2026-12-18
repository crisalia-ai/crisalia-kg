"""Tests for `parser.lettori.akn`."""

import re

from parser.lettori.akn import _cella_che_continua, _mancano_nel_pdf, _righe_pdf, verifica_differenza_akn


def conf(s):
    return re.sub(r"[\W_]+", "", s.lower())


RIGA = "Ministero del Lavoro e della Previdenza Sociale"
PDF = "GENERALE | Ministero del lavoro, della salute e delle politiche sociali | Visivo"
NOTA = "nome del ministero diverso"


def _d(n):
    return [{"akn": RIGA, "pdf": PDF, "nota": NOTA}] * n


def _prob(dich, volte_nel_pdf=3, volte_mancanti=3):
    nel_pdf = conf(" ".join([PDF] * volte_nel_pdf))
    return {k: v for k, v in verifica_differenza_akn(dich, [RIGA] * volte_mancanti, [RIGA], nel_pdf, conf).items() if v}


def test_tre_per_tre():
    assert _prob(_d(3)) == {}


def test_due_dichiarate_su_tre():
    assert list(_prob(_d(2))) == ["righe non dichiarate"]


def test_quattro_dichiarate_su_tre():
    assert list(_prob(_d(4), volte_nel_pdf=4)) == ["dichiarate ma non mancanti"]


def test_stringa_del_pdf_una_volta_sola():
    assert list(_prob(_d(3), volte_nel_pdf=1)) == ["stringhe del PDF presenti meno volte delle dichiarazioni uguali"]


def test_cella_che_continua_nella_pagina_dopo():
    prima = ["", "Controllo efficienza", "Visivo: Integrità di cricche,", "Se negativo: scartare"]
    assert _cella_che_continua(prima, ["", "", "distacchi ed ossidazioni", ""])
    assert not _cella_che_continua(prima, ["", "Controllo marchio", "Visivo", "scartare"])
    assert not _cella_che_continua(["", "a.", "b", "c"], ["", "x", "", ""])
    assert not _cella_che_continua(prima, ["TUBI", "", "x", ""])
    assert not _cella_che_continua(["", "Controllo", "Visivo", "scartare"], ["", "", "Funzionale", ""])


def _tab(celle):
    return {"tipo": "tabella", "celle": celle}


def test_righe_pdf_senza_intestazioni_ripetute_e_con_le_celle_riunite():
    gruppo = [_tab([["A", "B"], ["uno", "testo,"]]), _tab([["A", "B"], ["", "continua"], ["due", "altro"]])]
    assert _righe_pdf(gruppo) == [["A", "B"], ["uno", "testo, continua"], ["due", "altro"]]


def test_mancano_riga_per_riga_e_ripiego():
    elementi = [
        _tab([["GENERALE", "Controllo", "scartare"]]),
        {"tipo": "testo", "testo": "x"},
        _tab([["MONTANTE", "Controllo", "scartare l'elemento"]]),
    ]
    akn = [
        ("tabella", [["GENERALE", "Controllo", "scartare"]]),
        ("tabella", [["MONTANTE", "Controllo", "ripristinare"]]),
    ]
    nel = conf(
        " ".join(" ".join(c for r in e["celle"] for c in r) if e["tipo"] == "tabella" else e["testo"] for e in elementi)
    )
    mancano, confronto = _mancano_nel_pdf(akn, elementi, nel, conf)
    assert mancano == ["ripristinare"] and confronto == ["riga per riga", "riga per riga"]
    mancano, confronto = _mancano_nel_pdf(akn[:1], elementi, nel, conf)
    assert confronto == ["1 tabelle nell'AKN, 2 nel PDF"]


def test_senza_nota_le_lettere_devono_stare_nel_pdf():
    dich = [{"akn": RIGA, "pdf": PDF}] * 3
    assert list(_prob(dich)) == ["righe dell'AKN con lettere o cifre che la stringa del PDF non ha"]
