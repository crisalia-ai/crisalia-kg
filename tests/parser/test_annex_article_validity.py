"""Tests for `parser.vigenza`."""

import copy

from parser import vigenza as V

ATTO = "rd-1926-1222"
CONT = ATTO + "/all-1"


def _par(k, art, testo, vig=None):
    n = {"id": "%s/par-%d" % (art, k), "tipo": "paragrafo", "num": str(k), "testo": testo, "figli": []}
    if vig:
        n["vigenza"] = vig
    return n


def _abr(data="1938-08-05", ab="rd-1938-1009", dt="1926-07-23"):
    return {"stato": "abrogato", "data_testo": dt, "abrogato_da": ab, "data_abrogazione": data}


def _art(num, figli, vig=None):
    aid = "%s/art-%s" % (CONT, num)
    return {
        "id": aid,
        "tipo": "articolo",
        "num": num,
        "figli": figli(aid),
        "vigenza": vig or {"stato": "vigente", "data_testo": None, "abrogato_da": None},
    }


def _doc(articoli, nomi, profilo="attachment_articolo"):
    prov = {CONT: dict(V.PROV_CONTENITORE_RICERCA)}
    for a, nome in zip(articoli, nomi):
        prov[a["id"]] = {"nome": nome}
    cont = {
        "id": CONT,
        "tipo": "allegato",
        "num": "1",
        "figli": articoli,
        "vigenza": {"stato": "vigente", "data_testo": None, "abrogato_da": None},
    }
    interno = {"provenienza": prov, "dubbi": []}
    if profilo:
        interno["profilo_ricerca"] = profilo
    return {"id": ATTO, "partizioni": [], "allegati": [cont], "_interno": interno}


def _stato(doc, num):
    n = next(f for f in doc["allegati"][0]["figli"] if f["num"] == num)
    return n["vigenza"]


def test_intestazione_e_segnaposto_abrogati_l_articolo_e_abrogato():
    a = _art(
        "1", lambda i: [_par(1, i, "Regolamento-art. 1"), _par(2, i, "Art. 1.", _abr()), _par(3, i, "Testo", _abr())]
    )
    d = _doc([a], ["Regolamento-art. 1"])
    V.articoli_annesso_abrogati(d)
    assert _stato(d, "1") == {
        "stato": "abrogato",
        "data_testo": "1926-07-23",
        "abrogato_da": "rd-1938-1009",
        "data_abrogazione": "1938-08-05",
    }
    assert d["_interno"]["articoli_annesso_abrogati"] == {
        a["id"]: {
            "abrogato_da": "rd-1938-1009",
            "data_abrogazione": "1938-08-05",
            "origine": "paragrafi_abrogati",
            "vigenza_prima": {"stato": "vigente", "data_testo": None, "abrogato_da": None},
        }
    }
    assert [f["id"] for f in a["figli"]] == [a["id"] + "/par-1", a["id"] + "/par-2", a["id"] + "/par-3"]
    assert "vigenza" not in a["figli"][0]


def test_articolo_con_testo_vero_non_cambia():
    a = _art("2", lambda i: [_par(1, i, "Regolamento-art. 2"), _par(2, i, "Il Ministro designa i funzionari.")])
    b = _art(
        "3",
        lambda i: [
            _par(1, i, "Art. 3"),
            _par(2, i, "Il Ministro designa.", None),
            _par(3, i, "((ARTICOLO ABROGATO))", _abr()),
        ],
    )
    d = _doc([a, b], ["Regolamento-art. 2", "Regolamento-art. 3"])
    prima = copy.deepcopy(d["allegati"])
    V.articoli_annesso_abrogati(d)
    assert d["allegati"] == prima
    assert "articoli_annesso_abrogati" not in d["_interno"]


def test_segnaposto_seguito_da_altro_testo_non_cambia():
    a = _art(
        "3",
        lambda i: [
            _par(1, i, "Regolamento-art. 3"),
            _par(2, i, "x", _abr()),
            _par(3, i, "Visto, d'ordine di Sua Maesta' il Re:"),
        ],
    )
    d = _doc([a], ["Regolamento-art. 3"])
    V.articoli_annesso_abrogati(d)
    assert _stato(d, "3")["stato"] == "vigente"


def test_il_primo_paragrafo_deve_essere_solo_l_intestazione():
    a = _art("4", lambda i: [_par(1, i, "Testo che non e' l'intestazione"), _par(2, i, "x", _abr())])
    d = _doc([a], ["Regolamento-art. 4"])
    V.articoli_annesso_abrogati(d)
    assert _stato(d, "4")["stato"] == "vigente"


def test_intestazione_art_n_o_nome_dell_attachment():
    for h in ("Art. 5.", "ARTICOLO 5", "art 5", "Regolamento - art. 5", "Regolamento-art. 5."):
        assert V.intestazione_articolo_annesso(h, "Regolamento - art. 5", "5") or V.intestazione_articolo_annesso(
            h, "Regolamento-art. 5", "5"
        ), h
    assert not V.intestazione_articolo_annesso("Art. 50", "Regolamento-art. 5", "5")
    assert not V.intestazione_articolo_annesso("Art. 5 Disposizioni", "Regolamento-art. 5", "5")
    assert V.intestazione_articolo_annesso(
        "Art. 2409 septiesdecies.", "Codice-art. 2409 septiesdecies", "2409 septiesdecies"
    )


def test_abrogante_non_riconoscibile_o_senza_data_si_segna_lo_stesso():
    a = _art(
        "6",
        lambda i: [
            _par(1, i, "Regolamento-art. 6"),
            _par(2, i, None, {"stato": "abrogato", "data_testo": None, "abrogato_da": None, "data_abrogazione": None}),
        ],
    )
    d = _doc([a], ["Regolamento-art. 6"])
    V.articoli_annesso_abrogati(d)
    assert _stato(d, "6") == {"stato": "abrogato", "data_testo": None, "abrogato_da": None, "data_abrogazione": None}


def test_data_e_abrogante_dell_ultima_serie_di_paragrafi():
    a = _art(
        "7",
        lambda i: [
            _par(1, i, "Regolamento-art. 7"),
            _par(2, i, "x", _abr("1938-08-05", "rd-1938-1009")),
            _par(3, i, "y", _abr("1950-01-01", "legge-1949-9", "1949-12-31")),
        ],
    )
    d = _doc([a], ["Regolamento-art. 7"])
    V.articoli_annesso_abrogati(d)
    assert _stato(d, "7") == {
        "stato": "abrogato",
        "data_testo": "1949-12-31",
        "abrogato_da": "legge-1949-9",
        "data_abrogazione": "1950-01-01",
    }
    b = _art(
        "8",
        lambda i: [
            _par(1, i, "Regolamento-art. 8"),
            _par(2, i, "x", _abr("1950-01-01", "legge-1949-9")),
            _par(3, i, "y", _abr("1950-01-01", "dl-1949-3")),
        ],
    )
    d = _doc([b], ["Regolamento-art. 8"])
    V.articoli_annesso_abrogati(d)
    assert _stato(d, "8")["abrogato_da"] is None and _stato(d, "8")["data_abrogazione"] == "1950-01-01"


def test_articolo_gia_abrogato_da_d1_resta_com_e_ed_entra_nella_traccia():
    v = _abr("2010-12-16", "dlgs-2010-212")
    a = _art("9", lambda i: [_par(1, i, "Regolamento-art. 9"), _par(2, i, "x")], vig=v)
    d = _doc([a], ["Regolamento-art. 9"])
    V.articoli_annesso_abrogati(d)
    assert _stato(d, "9") == v
    assert d["_interno"]["articoli_annesso_abrogati"][a["id"]]["origine"] == "segnaposto_nell_articolo"


def test_senza_il_profilo_o_fuori_dai_contenitori_del_profilo_non_cambia_nulla():
    a = _art("1", lambda i: [_par(1, i, "Regolamento-art. 1"), _par(2, i, "x", _abr())])
    d = _doc([a], ["Regolamento-art. 1"], profilo=None)
    V.articoli_annesso_abrogati(d)
    assert _stato(d, "1")["stato"] == "vigente" and "articoli_annesso_abrogati" not in d["_interno"]
    a2 = _art("2", lambda i: [_par(1, i, "Allegato A-art. 2"), _par(2, i, "x", _abr())])
    d2 = _doc([a2], ["Allegato A-art. 2"])
    d2["_interno"]["provenienza"][CONT] = {"nome": "Allegato A"}
    V.articoli_annesso_abrogati(d2)
    assert _stato(d2, "2")["stato"] == "vigente"


def test_traccia_con_lo_stato_di_prima_per_la_serie_finale():
    prima = {"stato": "vigente", "data_testo": None, "abrogato_da": None}
    a = _art("1", lambda i: [_par(1, i, "Regolamento-art. 1"), _par(2, i, "x", _abr())], vig=dict(prima))
    d = _doc([a], ["Regolamento-art. 1"])
    V.articoli_annesso_abrogati(d)
    assert d["_interno"]["articoli_annesso_abrogati"][a["id"]]["vigenza_prima"] == prima
