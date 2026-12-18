"""Tests for `parser.schema`, `parser.struttura`."""

import copy

import pytest

from parser.schema import costruisci_id, norm_num, pacchetto, valida


def test_documento_valido(doc_valido):
    assert valida(doc_valido) == []


@pytest.mark.parametrize(
    "percorso,atteso",
    [
        (
            [("titolo", "I"), ("capo", "II"), ("articolo", "4"), ("comma", "1"), ("lettera", "a)")],
            "dpr-1955-547/art-4/co-1/lett-a",
        ),
        ([("titolo", "I"), ("capo", "II")], "dpr-1955-547/tit-1/capo-2"),
        ([("articolo", "Art. 3bis"), ("comma", "1-bis")], "dpr-1955-547/art-3-bis/co-1-bis"),
        ([("allegato", "XLIII-TER"), ("paragrafo", "1")], "dpr-1955-547/all-43-ter/par-1"),
        ([("allegato", "3A")], "dpr-1955-547/all-3a"),
        ([("allegato", "I"), ("articolo", "2"), ("lettera", "l-bis)")], "dpr-1955-547/all-1/art-2/lett-l-bis"),
    ],
)
def test_costruisci_id(percorso, atteso):
    assert costruisci_id("dpr-1955-547", percorso) == atteso


@pytest.mark.parametrize(
    "tipo,num,atteso",
    [
        ("articolo", "Art. 4.", "4"),
        ("articolo", "3 bis", "3-bis"),
        ("articolo", "286.sexies", "286-sexies"),
        ("lettera", "a)", "a"),
        ("lettera", "abis)", "a-bis"),
        ("comma", "1.", "1"),
        ("capo", "VI", "6"),
        ("titolo", "XIII", "13"),
        ("lettera", "i)", "i"),
        ("articolo", "Art. 941-quindecies.", "941-quinquiesdecies"),
        ("articolo", "Art. 941-septies-decies.", "941-septiesdecies"),
        ("comma", "2-nonies", "2-novies"),
    ],
)
def test_norm_num(tipo, num, atteso):
    assert norm_num(tipo, num) == atteso


def test_id_non_ricostruibile(doc_valido):
    d = copy.deepcopy(doc_valido)
    d["partizioni"][0]["figli"][0]["figli"][0]["id"] = "dpr-1955-547/tit-1/capo-1/art-1"
    assert any(e.startswith("id non ricostruibile") for e in valida(d))


def test_id_duplicato(doc_valido):
    d = copy.deepcopy(doc_valido)
    capo = d["partizioni"][0]["figli"][0]
    capo["figli"].append(copy.deepcopy(capo["figli"][0]))
    assert any(e.startswith("id duplicato") for e in valida(d))


def test_annidamento_vietato(doc_valido):
    d = copy.deepcopy(doc_valido)
    comma = d["partizioni"][0]["figli"][0]["figli"][0]["figli"][0]
    comma["figli"].append(
        {
            "id": comma["id"] + "/art-9",
            "tipo": "articolo",
            "num": "9",
            "vigenza": {"stato": "vigente", "data_testo": None, "abrogato_da": None},
            "figli": [],
        }
    )
    assert any(e.startswith("annidamento") for e in valida(d))


def test_vigenza_obbligatoria_su_articolo(doc_valido):
    d = copy.deepcopy(doc_valido)
    del d["partizioni"][0]["figli"][0]["figli"][0]["vigenza"]
    assert any("vigenza" in e for e in valida(d))


def test_interno_solo_al_primo_livello(doc_valido):
    d = copy.deepcopy(doc_valido)
    d["partizioni"][0]["_interno"] = {"metodo": "akn"}
    assert valida(d)


def test_pacchetto_toglie_interno(doc_valido):
    d = copy.deepcopy(doc_valido)
    d["_interno"] = {"testo_fonte": {}}
    assert valida(d) == []
    p = pacchetto(d)
    assert "_interno" not in p and "_interno" in d


@pytest.mark.parametrize(
    "testo,valido",
    [
        ("", False),
        ("   ", False),
        ("((", False),
        (" )) ", False),
        ("Testo.", True),
        ("(( testo inserito ))", True),
        (None, True),
    ],
)
def test_testo_vuoto_o_solo_marcatori(doc_valido, testo, valido):
    d = copy.deepcopy(doc_valido)
    comma = d["partizioni"][0]["figli"][0]["figli"][0]["figli"][0]
    comma["testo"] = testo
    assert (valida(d) == []) is valido, valida(d)


def test_paragrafo_vuoto_non_creato():
    from parser.struttura import Costruttore

    b = Costruttore("x")
    assert b.paragrafo("") is None and b.paragrafo("((") is None and b.paragrafo("))") is None
    assert b.paragrafo("Testo.")["testo"] == "Testo."


def test_comma_con_etichetta_decimale():
    assert norm_num("comma", "3.1.") == "3-1" and norm_num("comma", "3.2.1") == "3-2-1"
    assert costruisci_id("dlgs-2008-81", [("articolo", "18"), ("comma", "3.1")]) == "dlgs-2008-81/art-18/co-3-1"
    assert norm_num("comma", "3 bis") == "3-bis" and norm_num("articolo", "286.sexies") == "286-sexies"
    assert norm_num("comma", "10-ter.1.") == "10-ter-1"


def test_lettere_che_sembrano_romani():
    from parser.schema import norm_num

    assert [norm_num("allegato", x) for x in ("A", "C", "D", "M", "L", "LI", "XLIII ter")] == [
        "a",
        "c",
        "d",
        "m",
        "50",
        "51",
        "43-ter",
    ]
