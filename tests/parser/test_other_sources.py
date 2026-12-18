"""Tests for `parser.struttura`, `parser.lettori.akn`, `parser.vigenza`."""

import hashlib

import pytest

from parser import struttura, vigenza


def test_registra_altra_fonte(tmp_path):
    f = tmp_path / "X_20080514.xml"
    f.write_bytes(b"<akn/>")
    interno = {}
    struttura.registra_altra_fonte(
        interno,
        "x",
        ["all-XXI", "x/all-XXI/par-1", "art-2"],
        f,
        {"eId": "art_2"},
        "versione_giorno_prima",
        struttura.registri_vuoti(),
    )
    v = interno["altre_fonti"][0]
    assert v["dove"] == ["x/all-21", "x/art-2"]
    assert v["file"] == "X_20080514.xml" and v["sha256"] == hashlib.sha256(b"<akn/>").hexdigest()
    assert v["nel_file"] == {"eId": "art_2"} and v["parte"] == "tutto"
    with pytest.raises(ValueError):
        struttura.registra_altra_fonte(
            interno, "x", ["art-1"], f, {"eId": "a"}, "fuori elenco", struttura.registri_vuoti()
        )
    with pytest.raises(ValueError):
        struttura.registra_altra_fonte(interno, "x", ["art-1"], f, {"eId": "a"}, "versione_giorno_prima", {})


def test_nel_file():
    assert struttura.nel_file({"eId": "art_1", "versione": "1"}) == {"eId": "art_1"}
    assert struttura.nel_file({"elemento": "preamble"}) == {"elemento": "preamble"}
    assert struttura.nel_file({"nome": "Allegato I"}) == {"nome": "Allegato I"}
    with pytest.raises(ValueError):
        struttura.nel_file({"wp": 3})


def test_registri_divisi_per_fonte():
    da = {
        "testo_fonte": {"x/art-8/co-2": {"testo": "t"}},
        "apparato": {},
        "scartato": [
            {"dove": "x/art-8", "testo": "(1)", "motivo": "apparato_normattiva", "dettaglio": "d"},
            {"dove": "x/art-8/co-1", "testo": "Art. 7", "motivo": "segnaposto_abrogazione", "dettaglio": "d"},
            {"dove": "x/art-9", "testo": "altro"},
        ],
        "spostato": [],
        "allegati_dal_pdf": [],
    }
    a = {"altre_fonti": [{"dove": ["x/art-8/co-1"], "registri": struttura.registri_vuoti()}]}
    out = vigenza.registri_della_partizione(da, "x/art-8", a)
    assert (
        out["scartato"] == [{"dove": "x/art-8", "testo": "(1)", "motivo": "apparato_normattiva", "dettaglio": "d"}]
        and "x/art-8/co-2" in out["testo_fonte"]
    )
    assert a["altre_fonti"][0]["registri"]["scartato"] == [
        {"dove": "x/art-8/co-1", "testo": "Art. 7", "motivo": "segnaposto_abrogazione", "dettaglio": "d"}
    ]


def test_punto_condiviso_e_prima_riga():
    prov = {
        "x/art-36": {"eId": "art_36"},
        "x/art-36/co-14": {"eId": "art_36"},
        "x/art-36/co-15": {"eId": "art_36"},
        "x/art-37": {"eId": "art_37"},
        "x/art-37/co-1": {"eId": "art_37__para_1"},
    }
    assert vigenza._punto_condiviso(prov, "x/art-36/co-15", {"eId": "art_36"})
    assert not vigenza._punto_condiviso(prov, "x/art-37/co-1", {"eId": "art_37__para_1"})
    assert not vigenza._punto_condiviso(prov, "x/art-37", {"eId": "art_37"})
    nodo = {"id": "x/art-36/co-15", "etichetta": "15.", "testo": "All'articolo 116 del testo unico", "figli": []}
    assert vigenza._prima_riga(nodo, {}) == "15. All'articolo 116 del testo unico"
    assert vigenza._prima_riga(nodo, {"x/art-36/co-15": {"testo": "All'art. 116"}}) == "15. All'art. 116"


def test_da_vale_per_un_nodo(tmp_path):
    f = tmp_path / "X_1.xml"
    f.write_bytes(b"<a/>")
    interno = {}
    struttura.registra_altra_fonte(
        interno,
        "x",
        ["art-1/co-2"],
        f,
        {"eId": "art_1"},
        "versione_giorno_prima",
        struttura.registri_vuoti(),
        da="2. Il testo",
    )
    assert interno["altre_fonti"][0]["da"] == "2. Il testo"
    with pytest.raises(ValueError):
        struttura.registra_altra_fonte(
            interno,
            "x",
            ["art-1/co-2", "art-1/co-3"],
            f,
            {"eId": "art_1"},
            "versione_giorno_prima",
            struttura.registri_vuoti(),
            da="2.",
        )


def test_rubrica_dal_contenitore_fuori_dai_registri():
    from parser.lettori.akn import MOTIVO_RUBRICA_DAL_CONTENITORE

    da = {
        "testo_fonte": {},
        "apparato": {},
        "scartato": [],
        "spostato": [
            {"dove": "x/art-9", "testo": "Solai.", "motivo": MOTIVO_RUBRICA_DAL_CONTENITORE},
            {"dove": "x/art-9", "testo": "altro", "motivo": "m"},
        ],
    }
    out = vigenza.registri_della_partizione(da, "x/art-9", {})
    assert [v["testo"] for v in out["spostato"]] == ["altro"]


def test_richiami_dell_articolo_nei_registri_della_lettera():
    da = {
        "testo_fonte": {},
        "apparato": {},
        "spostato": [],
        "scartato": [
            {"dove": "x/art-41", "testo": "(1)", "motivo": "apparato_normattiva"},
            {"dove": "x/art-41", "testo": "Art. 41", "motivo": "altro"},
            {"dove": "x/art-42", "testo": "(2)", "motivo": "apparato_normattiva"},
        ],
    }
    out = vigenza.registri_della_partizione(da, "x/art-41/co-3/lett-a", {})
    assert [v["testo"] for v in out["scartato"]] == ["(1)"]


def test_richiamo_dell_articolo_a_una_sola_voce_per_file():
    from parser.vigenza import registri_della_partizione

    da = {
        "testo_fonte": {},
        "apparato": {},
        "spostato": [],
        "scartato": [{"dove": "x/art-37", "testo": "(4)", "motivo": "apparato_normattiva", "dettaglio": ""}],
    }
    usate = set()
    r1 = registri_della_partizione(da, "x/art-37/co-1", {}, usate)
    r2 = registri_della_partizione(da, "x/art-37/co-2", {}, usate)
    assert [v["testo"] for v in r1["scartato"]] == ["(4)"] and r2["scartato"] == []


def test_apparato_dell_articolo_a_una_sola_voce_per_file():
    from parser.vigenza import registri_della_partizione

    da = {"testo_fonte": {}, "spostato": [], "scartato": [], "apparato": {"x/art-37": ["AGGIORNAMENTO (4)"]}}
    usate = set()
    r1 = registri_della_partizione(da, "x/art-37/co-1", {}, usate)
    r2 = registri_della_partizione(da, "x/art-37/co-2", {}, usate)
    assert r1["apparato"] == {"x/art-37": ["AGGIORNAMENTO (4)"]} and r2["apparato"] == {}


def test_chiave_dell_apparato_e_l_id_della_partizione():
    from parser.lettori.akn import LettoreAKN

    class _B:
        interno = {"apparato": {}}

    lt = LettoreAKN.__new__(LettoreAKN)
    lt.b, lt.atto = _B(), {"id": "x"}
    lt._apparato("all-I bis", ["AGGIORNAMENTO (1)"])
    lt._apparato("art-3", ["AGGIORNAMENTO (2)"])
    assert sorted(lt.b.interno["apparato"]) == ["x/all-1-bis", "x/art-3"]


def test_spostati_della_partizione_sostituita_da_d1():
    from parser.vigenza import _pota_spostati

    interno = {
        "spostato": [
            {"dove": "x/art-1", "testo": "Attivita' soggette.", "motivo": "m"},
            {"dove": "x/art-2", "testo": "Altro.", "motivo": "m"},
        ]
    }
    nuovo = {"id": "x/art-1", "rubrica": "Attivita' soggette.", "figli": []}
    _pota_spostati(interno, "x/art-1", nuovo)
    assert len(interno["spostato"]) == 2
    _pota_spostati(interno, "x/art-1", nuovo, tutti=True)
    assert [s["dove"] for s in interno["spostato"]] == ["x/art-2"]


def test_rubrica_alternativa_fuori_dai_registri_d1():
    from parser.vigenza import registri_della_partizione

    da = {
        "testo_fonte": {},
        "apparato": {},
        "spostato": [],
        "scartato": [
            {
                "dove": "x/art-184",
                "testo": "Sollevamento e trasporto persone.",
                "motivo": "rubrica_alternativa",
                "dettaglio": "d",
            },
            {"dove": "x/art-184", "testo": "(1)", "motivo": "apparato_normattiva", "dettaglio": "d"},
        ],
    }
    r = registri_della_partizione(da, "x/art-184", {})
    assert [v["motivo"] for v in r["scartato"]] == ["apparato_normattiva"]
