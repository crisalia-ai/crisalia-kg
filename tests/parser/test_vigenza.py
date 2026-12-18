"""Tests for `parser.struttura`, `parser.lettori.akn`, `parser.vigenza`."""

import copy

from parser import struttura, vigenza


def _n(tipo, num, pid, testo=None, figli=(), **altri):
    d = {"id": pid, "tipo": tipo, "num": num, "figli": list(figli)}
    if testo is not None:
        d["testo"] = testo
    d.update(altri)
    return d


def test_successivo():
    assert struttura.successivo("comma", "1", "2")
    assert struttura.successivo("comma", "1", "1-bis")
    assert struttura.successivo("comma", "1-bis", "1-ter")
    assert struttura.successivo("comma", "1-bis", "2")
    assert not struttura.successivo("comma", "1", "3")
    assert not struttura.successivo("comma", "1", "1-ter")


def test_commi_seguenti():
    t = "Il datore di lavoro … ai commi successivi. 1- bis. COMMA ABROGATO DAL D.LGS. 14 SETTEMBRE 2015, N. 151 ."
    proprio, altri = struttura.commi_seguenti(t, "1")
    assert proprio == "Il datore di lavoro … ai commi successivi."
    assert [(n, r[:14]) for _, n, r in altri] == [("1-bis", "COMMA ABROGATO")]
    assert struttura.commi_seguenti("Dal 1° gennaio 2008. 5. Il ministro …", "1") == (
        "Dal 1° gennaio 2008. 5. Il ministro …",
        [],
    )


def test_numeri_in_linea():
    t = (
        "revisione della normativa: 1) migliorare l'efficacia; 2) NUMERO ABROGATO DAL D.LGS. 18 APRILE 2016, N. "
        "50 ; 3) ridurre i costi;"
    )
    intro, numeri = struttura.numeri_in_linea(t)
    assert intro == "revisione della normativa:"
    assert [n for _, n, _ in numeri] == ["1", "2", "3"]
    assert numeri[1][2].startswith("NUMERO ABROGATO")
    assert struttura.numeri_in_linea("vedi il punto: 1) sopra")[1] == []
    assert struttura.numeri_in_linea("a) primo; 2) secondo; 3) terzo")[1] == []


def test_trova_partizione_contenitore_frammento():
    art = _n(
        "articolo",
        "35",
        "x/art-35",
        figli=[
            _n("comma", "1", "x/art-35/co-1", "Testo vigente. PERIODO SOPPRESSO DAL D.LGS. 3 AGOSTO 2009,N.106 ."),
            _n("comma", "2", "x/art-35/co-2", "COMMA ABROGATO DALLA L. 24 DICEMBRE 2007, N. 244 ."),
            _n(
                "comma",
                "3",
                "x/art-35/co-3",
                "Introduzione:",
                figli=[
                    _n("lettera", "a", "x/art-35/co-3/lett-a", "LETTERA SOPPRESSA DAL D.L. 10 AGOSTO 2023, N. 104 ;"),
                    _n("lettera", "b", "x/art-35/co-3/lett-b", "testo"),
                ],
            ),
        ],
    )
    capo = _n(
        "capo",
        "2",
        "x/capo-2",
        rubrica="PROTEZIONE … DURANTE IL LAVORO. CAPO ABROGATO DAL D.LGS. 25 LUGLIO 2006, N. 257",
        figli=[art],
    )
    voci = vigenza.trova([capo])
    tipi = sorted((v["tipo"], v["id"]) for v in voci)
    assert tipi == [
        ("contenitore", "x/capo-2"),
        ("frammento", "x/art-35/co-1"),
        ("partizione", "x/art-35/co-2"),
        ("partizione", "x/art-35/co-3/lett-a"),
    ]
    fr = [v for v in voci if v["tipo"] == "frammento"][0]["frammento"]
    assert vigenza._togli_frammento("Testo vigente. " + fr, fr) == "Testo vigente."


def test_articolo_tutto_segnaposto_con_etichetta():
    art = _n(
        "articolo",
        "49-undevicies",
        "x/art-49-undevicies",
        figli=[
            _n(
                "comma",
                "1",
                "x/art-49-undevicies/co-1",
                "Art. 49-noniesdecies PROVVEDIMENTO ABROGATO DAL D.LGS. 9 APRILE 2008, N. 81",
            )
        ],
    )
    assert [v["id"] for v in vigenza.trova([art])] == ["x/art-49-undevicies"]
    vivo = _n("articolo", "2", "x/art-2", figli=[_n("comma", "1", "x/art-2/co-1", "Il comma è abrogato dalla legge.")])
    assert vigenza.trova([vivo]) == []


def test_per_completezza_disfa_le_sostituzioni():
    orig = _n("comma", "2", "x/art-1/co-2", "COMMA ABROGATO DALLA L. 1 GENNAIO 2000, N. 1.")
    nuovo = _n(
        "comma",
        "2",
        "x/art-1/co-2",
        "Testo del giorno prima.",
        vigenza={
            "stato": "abrogato",
            "data_testo": "1999-12-31",
            "abrogato_da": "legge-2000-1",
            "data_abrogazione": "2000-01-01",
        },
    )
    doc = {
        "id": "x",
        "partizioni": [_n("articolo", "1", "x/art-1", figli=[nuovo])],
        "allegati": [],
        "_interno": {
            "testo_fonte": {},
            "sostituzioni": [{"id": "x/art-1/co-2", "tipo": "partizione", "originale": copy.deepcopy(orig)}],
        },
    }
    d = struttura.per_completezza(doc)
    assert d["partizioni"][0]["figli"][0] == orig
    assert doc["partizioni"][0]["figli"][0]["testo"] == "Testo del giorno prima."


def test_caratteri_c1_di_normattiva():
    from parser.lettori.akn import pulisci

    assert pulisci("A decorrere dal 1" + chr(0x9B) + " gennaio 1993", set()) == "A decorrere dal 1° gennaio 1993"
    assert pulisci(chr(0x93) + "B3" + chr(0x94), set()) == "“B3”"


def _ab(data, da):
    return {"stato": "abrogato", "data_testo": None, "abrogato_da": da, "data_abrogazione": data}


class _FonteFinta:
    def __init__(self, xml):
        self.xml = xml

    def akn(self, atto_id, vigenza=None):
        if self.xml is None:
            raise vigenza_mod.DatoMancante(atto_id)
        return self.xml, "20260930"


vigenza_mod = vigenza
NS = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
XML_ABROGANTE = (
    '<akomaNtoso xmlns="%s"><body>'
    "<article><num>Art. 3.</num><paragraph><p>Le norme del D.P.R. 27 aprile 1955, n. 547 restano.</p>"
    "</paragraph><paragraph><p>Altre norme sono abrogate.</p></paragraph></article>"
    "<article><num>Art. 303.</num><p>Il D.P.R. 27 aprile 1955, n. 547 resta citato.</p></article>"
    "<article><num>Art. 304.</num><p>Sono abrogati: a) il decreto 27 aprile 1955, n. 547;</p></article>"
    "</body></akomaNtoso>" % NS
).encode("utf-8")


def _doc(*vig):
    arts = [_n("articolo", str(i + 1), "x/art-%d" % (i + 1), vigenza=v) for i, v in enumerate(vig)]
    return {
        "id": "x",
        "estremi": {"tipo": "dpr", "numero": 547, "anno": 1955, "data": "1955-04-27", "titolo": "T"},
        "partizioni": arts,
        "allegati": [],
        "_interno": {"dubbi": []},
    }


def test_stato_atto_abrogato_per_intero():
    d = _doc(_ab("2008-05-15", "dlgs-2008-81"), _ab("2002-01-23", "dpr-2001-462"))
    v = vigenza.stato_atto(d, _FonteFinta(XML_ABROGANTE))
    assert v == {
        "stato": "abrogato",
        "data_testo": "2008-05-14",
        "abrogato_da": "dlgs-2008-81",
        "data_abrogazione": "2008-05-15",
        "articolo_abrogante": "304",
    }


def test_stato_atto_con_un_articolo_vigente():
    d = _doc(_ab("2008-05-15", "dlgs-2008-81"), {"stato": "vigente", "data_testo": None, "abrogato_da": None})
    assert vigenza.stato_atto(d, _FonteFinta(XML_ABROGANTE)) is None


def test_articolo_abrogante_assente_o_ambiguo():
    e = {"data": "1955-04-27", "numero": 547}
    assert vigenza.articolo_abrogante(e, "dlgs-2008-81", _FonteFinta(None)) is None
    due = XML_ABROGANTE.replace(b"resta citato", b"e' abrogato")
    assert vigenza.articolo_abrogante(e, "dlgs-2008-81", _FonteFinta(due)) is None


def test_segnaposto_confermato_l_abrogazione():
    art = _n(
        "articolo",
        "24",
        "x/art-24",
        figli=[
            _n(
                "paragrafo",
                "1",
                "x/art-24/par-1",
                "IL D.LGS. 9 APRILE 2008, N. 81 HA CONFERMATO L'ABROGAZIONE DEL PRESENTE ARTICOLO",
            )
        ],
    )
    assert vigenza.trova([art]) == [{"id": "x/art-24", "tipo": "partizione"}]


def test_stato_partizione_con_solo_avviso():
    from parser.vigenza import Risalita

    r = object.__new__(Risalita)
    voce = {"id": "x/all-11", "tipo": "partizione"}
    vuoto = {"id": "x/all-11", "tipo": "allegato", "num": "XI", "figli": []}
    con_avviso = {"_interno": {"contenuto_non_riprodotto": ["x/all-11"]}}
    senza = {"_interno": {}}
    r._docs = {
        "20050101": (con_avviso, {"x/all-11": vuoto}, "2005-01-01"),
        "20050102": (senza, {"x/all-11": vuoto}, "2005-01-02"),
        "20050103": (con_avviso, {}, "2005-01-03"),
    }
    assert r._stato("20050101", voce) == "testo"
    assert r._stato("20050102", voce) == "assente"
    assert r._stato("20050103", voce) == "assente"
