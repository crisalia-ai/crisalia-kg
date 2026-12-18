"""Tests for `parser.punti_allegati`, `parser.schema`."""

import pytest


def _piano(righe, corr=None):
    from parser.punti_allegati import piano

    return piano([("paragrafo", r) for r in righe], corr)


def _ids(radice):
    from parser.punti_allegati import _tutte

    return [(u.tipo, u.chiave, u.implicito) for u in _tutte(radice)]


def test_punti_impliciti_e_id_piatti():
    r, an, _ = _piano(
        [
            "1. AMBIENTI",
            "1.1 Stabilità",
            "1.1.1. Gli edifici.",
            "1.1.2. Gli stessi.",
            "1.3.15.1. Le parti.",
            "Un paragrafo senza numero.",
            "1.3.15.2. Le piattaforme.",
        ]
    )
    ids = _ids(r)
    assert (
        ("punto", "pt-1-1-1", False) in ids and ("punto", "pt-1-3-15", True) in ids and ("punto", "pt-1-3", True) in ids
    )
    assert any(a["tipo"] == "salto" and a["viene"] == "1.3" for a in an)
    assert not any(a["tipo"] == "duplicato" for a in an)


def test_numeri_dentro_un_punto_titolo():
    r, an, _ = _piano(
        ["5. Corsi", "5.1 Inquadramento didattico", "1. Il corso.", "2. Il secondo.", "5.2 Esame", "1. La prova."]
    )
    ids = [x[1] for x in _ids(r)]
    assert "pt-5-1/num-1" in ids and "pt-5-1/num-2" in ids and "pt-5-2/num-1" in ids


def test_sezione_dopo_un_titolo_e_lettere():
    r, an, _ = _piano(
        [
            "1. Spogliatoi",
            "1.1. I locali.",
            "PRESCRIZIONI PER I POSTI DI LAVORO",
            "1. Porte",
            "a) prima;",
            "b) seconda.",
            "- trattino",
        ]
    )
    ids = [x[1] for x in _ids(r)]
    assert "sez-1/pt-1-1" in ids and "sez-2/pt-1" in ids and "sez-2/pt-1/lett-b" in ids
    assert not any(a["tipo"] == "duplicato" for a in an)


def test_allegato_piatto_e_duplicati():
    assert _piano(["Testo senza numeri.", "Altro testo."]) is None
    r, an, _ = _piano(["1. Uno.", "2. Due.", "2. 1.8.2. Refuso."])
    dup = [a for a in an if a["tipo"] == "duplicato"]
    assert dup and dup[0]["chiave"] == "pt-2"
    corr = [{"paragrafo": "2. 1.8.2.", "tipo": "numero", "numero": "2.1.8.2", "etichetta": "2. 1.8.2."}]
    r, an, usate = _piano(["1. Uno.", "2. Due.", "2. 1.8.2. Refuso."], corr)
    assert not any(a["tipo"] == "duplicato" for a in an) and usate == corr
    assert ("punto", "pt-2-1-8-2", False) in _ids(r)


def test_id_e_schema():
    from parser.schema import costruisci_id, norm_num

    assert norm_num("punto", "1.5.4") == "1-5-4"
    assert (
        costruisci_id("x", [("allegato", "4"), ("punto", "1"), ("punto", "1.5"), ("punto", "1.5.4")])
        == "x/all-4/pt-1-5-4"
    )
    assert (
        costruisci_id("x", [("allegato", "4"), ("punto", "5"), ("punto", "5.1"), ("numero", "2")])
        == "x/all-4/pt-5-1/num-2"
    )
    assert (
        costruisci_id("x", [("allegato", "13"), ("sezione", "2"), ("punto", "1"), ("lettera", "b")])
        == "x/all-13/sez-2/pt-1/lett-b"
    )
