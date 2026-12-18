"""Tests for `parser.lettori.akn`, `parser.struttura`."""

import xml.etree.ElementTree as ET

from parser.lettori.akn import LettoreAKN

X = (
    '<article xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0" eId="art_36-bis">'
    '<num>Art. 36-bis</num><paragraph eId="art_36-bis__para_7"><num>7.</num><list>'
    '<intro eId="art_36-bis__para_7__intro_1"><p>Modifiche:</p></intro>'
    '<point eId="art_36-bis__para_7.__point_a"><num>a)</num><content><p>il comma 3; (36)</p></content></point>'
    '<point eId="art_36-bis__para_7.__point_b"><num>b)</num><content><p>il comma 3; (36)</p></content></point>'
    "</list></paragraph></article>"
)


class _B:
    def __init__(self):
        self.interno = {}

    def scarta(self, dove, testo, motivo, dettaglio):
        self.interno.setdefault("scartato", []).append({"dove": "x/" + dove, "testo": testo, "motivo": motivo})


def _lettore():
    lt = LettoreAKN.__new__(LettoreAKN)
    lt.b = _B()
    lt._richiami_da_precisare = []
    return lt


def _doc(lt):
    return {
        "_interno": dict(
            lt.b.interno,
            provenienza={
                "x/art-36-bis/co-7": {"eId": "art_36-bis__para_7"},
                "x/art-36-bis/co-7/lett-a": {"eId": "art_36-bis__para_7.__point_a"},
                "x/art-36-bis/co-7/lett-a/nov-1": {"eId": "art_36-bis__para_7.__point_a"},
                "x/art-36-bis/co-7/lett-b": {"eId": "art_36-bis__para_7.__point_b"},
            },
        )
    }


def test_richiamo_sulla_lettera():
    art = ET.fromstring(
        X.replace("il comma 3; (36)</p></content></point><point", "il comma 5; (36)</p></content></point><point", 1)
    )
    lt = _lettore()
    lt._pulita("il comma 5; (36)", {"36"}, "art-36-bis", art)
    doc = _doc(lt)
    lt._precisa_richiami(doc)
    assert doc["_interno"]["scartato"][0]["dove"] == "x/art-36-bis/co-7/lett-a"
    assert "richiami_sull_articolo" not in doc["_interno"]


def test_riga_in_due_lettere_va_a_una_lettera_ciascuna():
    art = ET.fromstring(X)
    lt = _lettore()
    lt._pulita("il comma 3; (36)", {"36"}, "art-36-bis", art)
    lt._pulita("il comma 3; (36)", {"36"}, "art-36-bis", art)
    doc = _doc(lt)
    lt._precisa_richiami(doc)
    assert [s["dove"] for s in doc["_interno"]["scartato"]] == ["x/art-36-bis/co-7/lett-a", "x/art-36-bis/co-7/lett-b"]
    assert "richiami_sull_articolo" not in doc["_interno"]


def test_voce_di_scartato_con_il_file():
    import pytest

    from parser.struttura import registra_scarto

    interno = {}
    registra_scarto(interno, "x", "all-37", "ALLEGATO", "sostituito_da_altra_fonte", "d", "f.zip", "ab")
    registra_scarto(interno, "x", "all-37", "ALLEGATO", "sostituito_da_altra_fonte", "d")
    assert interno["scartato"][0]["file"] == "f.zip" and interno["scartato"][0]["sha256"] == "ab"
    assert "file" not in interno["scartato"][1]
    with pytest.raises(ValueError):
        registra_scarto(interno, "x", "all-37", "ALLEGATO", "sostituito_da_altra_fonte", "d", "f.zip")


def test_parte_intestazione_ammessa():
    import pytest

    from parser.struttura import registra_altra_fonte, registri_vuoti

    interno = {}
    with pytest.raises(ValueError):
        registra_altra_fonte(
            interno,
            "x",
            ["art-9"],
            __file__,
            {"eId": "chp_VIII"},
            "versione_giorno_prima",
            registri_vuoti(),
            parte="num",
        )
    registra_altra_fonte(
        interno,
        "x",
        ["art-9"],
        __file__,
        {"eId": "chp_VIII"},
        "versione_giorno_prima",
        registri_vuoti(),
        parte="intestazione",
    )
    assert interno["altre_fonti"][0]["parte"] == "intestazione"


def test_titoletto_di_gruppo():
    import xml.etree.ElementTree as ET

    from parser.lettori.akn import NS, LettoreAKN

    class _B:
        interno = {}

    x = ET.fromstring(
        '<chapter xmlns="%s"><num>Scariche atmosferiche.</num>'
        "<article><num>Art. 38.</num></article><article><num>Art. 39.</num></article>"
        "<article><num>Art. 40.</num></article></chapter>" % NS.strip("{}")
    )
    lt = LettoreAKN.__new__(LettoreAKN)
    lt.b, lt.atto, lt.scelti = _B(), {"id": "x"}, None
    lt._titoletto_di_gruppo(x, "Scariche atmosferiche.")
    assert lt.b.interno["titoletti_di_gruppo"] == {
        "x/art-38": {"titoletto": "Scariche atmosferiche.", "articoli_seguenti": ["x/art-39", "x/art-40"]}
    }


def test_titoletto_di_gruppo_in_coda_al_capo():
    import xml.etree.ElementTree as ET

    from parser.lettori.akn import NS, LettoreAKN

    class _B:
        interno = {}

    x = ET.fromstring(
        '<chapter xmlns="%s"><num>CAPO IV MACCHINE UTENSILI PER METALLI Torni.</num>'
        "<article><num>Art. 80.</num></article><article><num>Art. 81.</num></article>"
        "<article><num>Art. 82.</num><heading>Trapani.</heading></article></chapter>" % NS.strip("{}")
    )
    lt = LettoreAKN.__new__(LettoreAKN)
    lt.b, lt.atto, lt.scelti = _B(), {"id": "x"}, None
    lt._titoletto_di_gruppo(x, "Torni.")
    assert lt.b.interno["titoletti_di_gruppo"] == {
        "x/art-80": {"titoletto": "Torni.", "articoli_seguenti": ["x/art-81"]}
    }


def test_conferma_dei_titoletti():
    from parser.lettori.akn import LettoreAKN

    doc = {
        "partizioni": [
            {"id": "x/art-13", "rubrica": "(Uscite).", "figli": []},
            {"id": "x/art-38", "rubrica": "Scariche atmosferiche.", "figli": []},
            {"id": "x/art-10", "rubrica": "Attività soggette", "figli": []},
            {"id": "x/art-363", "rubrica": "Depositi di diverse qualità.", "figli": []},
        ],
        "_interno": {
            "rubriche_sostituite": {"x/art-13": {"heading": "Uscite dai locali di lavoro.", "rubrica": "(Uscite)."}},
            "titoletti_di_gruppo": {
                "x/art-13": {"titoletto": "Uscite dai locali di lavoro.", "articoli_seguenti": ["x/art-14"]},
                "x/art-38": {"titoletto": "Scariche atmosferiche.", "articoli_seguenti": ["x/art-39"]},
                "x/art-10": {"titoletto": "FEBBRAIO 2002, N. 25", "articoli_seguenti": ["x/art-11"]},
                "x/art-363": {"titoletto": "Depositi di diverse qualita'.", "articoli_seguenti": ["x/art-364"]},
            },
        },
    }
    LettoreAKN.__new__(LettoreAKN)._conferma_titoletti(doc)
    assert sorted(doc["_interno"]["titoletti_di_gruppo"]) == ["x/art-13", "x/art-363", "x/art-38"]


def test_rinvio_spezzato_in_due_lettere():
    from parser.struttura import Costruttore

    b = Costruttore("x")
    b.apri_articolo("58", "Art. 58.", None)
    b.comma_("1", "1.", "Il medico competente è punito:")
    b.lettera_("b", "b)", "con l'arresto per la violazione dell'articolo 25, comma 1, lettere b),")
    b.lettera_("c", "c)", "e g); c) con l'arresto fino a tre mesi;")
    b.lettera_("d", "d)", "con la sanzione.")
    doc = b.documento(
        {"tipo": "dlgs", "numero": 1, "anno": 2000, "data": None, "titolo": "t"}, {}, {"tipo": "completo"}
    )
    co = doc["partizioni"][0]["figli"][0]
    testi = [(n["etichetta"], n["testo"]) for n in co["figli"]]
    assert testi[0] == ("b)", "con l'arresto per la violazione dell'articolo 25, comma 1, lettere b), c) e g);")
    assert testi[1] == ("c)", "con l'arresto fino a tre mesi;")
    assert doc["_interno"]["rinvii_riuniti"][0]["testo_spostato"] == "e g);"


def test_rinvio_aperto_ultima_voce_si_riunisce():
    from parser.struttura import Costruttore

    b = Costruttore("x")
    b.apri_articolo("146", "Art. 146.", None)
    b.comma_("2", "2.", "I limiti sono stabiliti:")
    b.lettera_("c", "c)", "per gli studenti di cui all'articolo 120, comma 1, lettere c) e")
    b.lettera_("d", "d)", "i limiti annuali sono uguali alla metà.")
    doc = b.documento(
        {"tipo": "dlgs", "numero": 1, "anno": 2000, "data": None, "titolo": "t"}, {}, {"tipo": "completo"}
    )
    co = doc["partizioni"][0]["figli"][0]
    assert [(n["etichetta"], n["testo"]) for n in co["figli"]] == [
        (
            "c)",
            "per gli studenti di cui all'articolo 120, comma 1, lettere c) e d) i limiti annuali sono uguali "
            "alla metà.",
        )
    ]


def test_rinvio_aperto_senza_etichetta_ripetuta_resta():
    from parser.struttura import Costruttore

    b = Costruttore("x")
    b.apri_articolo("58", "Art. 58.", None)
    b.comma_("1", "1.", "Il medico competente è punito:")
    b.lettera_("b", "b)", "per la violazione delle lettere b),")
    b.lettera_("c", "c)", "con l'arresto fino a tre mesi;")
    b.lettera_("d", "d)", "con l'ammenda.")
    doc = b.documento(
        {"tipo": "dlgs", "numero": 1, "anno": 2000, "data": None, "titolo": "t"}, {}, {"tipo": "completo"}
    )
    co = doc["partizioni"][0]["figli"][0]
    assert co["figli"][1]["testo"] == "con l'arresto fino a tre mesi;"
    assert "rinvii_riuniti" not in doc["_interno"]


def test_paragrafi_spezzati_dentro_la_novella():
    from parser.struttura import Costruttore

    b = Costruttore("x")
    b.apri_articolo("26", "Art. 26.", None)
    b.comma_("1", "1.", "L'art. 393 è sostituito dal seguente:")
    b.paragrafo('"Art. 393. - 5. Le funzioni inerenti alla segreteria della commissione sono')
    b.paragrafo("disimpegnate da due funzionari del Ministero")
    b.paragrafo('del lavoro e della previdenza sociale.".')
    doc = b.documento(
        {"tipo": "dlgs", "numero": 1, "anno": 2000, "data": None, "titolo": "t"}, {}, {"tipo": "completo"}
    )
    nov = doc["partizioni"][0]["figli"][0]["figli"][0]
    assert nov["tipo"] == "novella"
    assert nov["testo"] == (
        '"Art. 393. - 5. Le funzioni inerenti alla segreteria della commissione sono disimpegnate '
        'da due funzionari del Ministero del lavoro e della previdenza sociale.".'
    )
    assert [u.get("novella") for u in doc["_interno"]["paragrafi_uniti"]] == [True, True]


def test_punteggiatura_finale_dalla_fonte():
    import pytest

    from parser.lettori.akn import LettoreAKN

    doc = {
        "id": "x",
        "partizioni": [
            {
                "id": "x/art-3",
                "tipo": "articolo",
                "figli": [
                    {
                        "id": "x/art-3/co-1",
                        "tipo": "comma",
                        "testo": "per le imprese di piccole dimensioni",
                        "figli": [],
                    }
                ],
            }
        ],
        "allegati": [],
        "_interno": {},
    }
    lt = LettoreAKN.__new__(LettoreAKN)
    lt.atto = {"punteggiatura_finale": [{"partizione": "art-3/co-1", "segno": ".", "fonte": "PDF p. 87"}]}
    lt._punteggiatura_finale(doc)
    assert doc["partizioni"][0]["figli"][0]["testo"] == "per le imprese di piccole dimensioni."
    assert doc["_interno"]["punteggiatura_fine_aggiunta"][0]["id"] == "x/art-3/co-1"
    with pytest.raises(ValueError):
        lt._punteggiatura_finale(doc)


def _doc_con_lettere(lettere):
    from parser.struttura import Costruttore

    b = Costruttore("x")
    b.apri_articolo("55", "Art. 55.", None)
    b.comma_("5", "5.", "Il datore di lavoro è punito:")
    for num, testo in lettere:
        b.lettera_(num, num + ")", testo)
    return b.documento(
        {"tipo": "dlgs", "numero": 1, "anno": 2000, "data": None, "titolo": "t"}, {}, {"tipo": "completo"}
    )


def test_voce_con_le_successive_incollate():
    doc = _doc_con_lettere(
        [("d", "con l'arresto;"), ("e", "con l'ammenda; f)con la sanzione; g) con altro; g-bis), con poco.")]
    )
    co = doc["partizioni"][0]["figli"][0]
    assert [(n["etichetta"], n["testo"]) for n in co["figli"]] == [
        ("d)", "con l'arresto;"),
        ("e)", "con l'ammenda;"),
        ("f)", "con la sanzione;"),
        ("g)", "con altro;"),
        ("g-bis)", "con poco."),
    ]
    vs = doc["_interno"]["voci_separate"]
    assert [v["nuova"] for v in vs] == ["x/art-55/co-5/lett-f", "x/art-55/co-5/lett-g", "x/art-55/co-5/lett-g-bis"]
    assert vs[0]["testo_fonte"].startswith("con l'ammenda; f)") and vs[2]["separatore"] == "; g-bis), "


def test_voce_incollata_solo_se_manca_la_sorella():
    doc = _doc_con_lettere([("e", "violazione delle lettere a); f) e g), punto 2;"), ("f", "con l'ammenda; h) altro.")])
    co = doc["partizioni"][0]["figli"][0]
    assert [n["etichetta"] for n in co["figli"]] == ["e)", "f)"]
    assert "voci_separate" not in doc["_interno"]


def test_rinvio_spezzato_fra_due_paragrafi():
    from parser.struttura import Costruttore

    b = Costruttore("x")
    b.apri_allegato("A", "Allegato A", None)
    for t in [
        "6.1. L'abilitazione deve essere rinnovata entro 5 anni di cui al punto",
        "5.2, previa verifica.",
        "si raccomanda di ricorrere all’art.",
        "191, che consente di attribuire.",
        "Fine del punto.",
        "7. Altro punto.",
    ]:
        b.paragrafo(t)
    doc = b.documento(
        {"tipo": "dlgs", "numero": 1, "anno": 2000, "data": None, "titolo": "t"}, {}, {"tipo": "completo"}
    )

    def righe(ns):
        for n in ns:
            yield " ".join(x for x in (n.get("etichetta"), n.get("testo")) if x)
            yield from righe(n["figli"])

    testi = [r for r in righe(doc["allegati"][0]["figli"]) if r]
    assert testi == [
        "6.1. L'abilitazione deve essere rinnovata entro 5 anni di cui al punto 5.2, previa verifica.",
        "si raccomanda di ricorrere all’art. 191, che consente di attribuire.",
        "Fine del punto.",
        "7. Altro punto.",
    ]
    assert [u.get("rinvio_troncato") for u in doc["_interno"]["paragrafi_uniti"]] == [True, True]


def test_voce_separata_virgola_nel_testo_della_fonte():
    doc = _doc_con_lettere([("d", "sub regionale; d-bis), il rispetto degli orari;"), ("e", "altro.")])
    co = doc["partizioni"][0]["figli"][0]
    assert [n["testo"] for n in co["figli"]] == ["sub regionale;", "il rispetto degli orari;", "altro."]
    assert doc["_interno"]["testo_fonte"]["x/art-55/co-5/lett-d-bis"]["testo"] == ", il rispetto degli orari;"
    doc = _doc_con_lettere([("e", "comma 4; f)con la sanzione.")])
    assert "x/art-55/co-5/lett-f" not in doc["_interno"]["testo_fonte"]


def test_tabella_di_una_cella_con_disegno_a_caratteri():
    import xml.etree.ElementTree as ET

    from parser.lettori.akn import NS, _voci_grezze

    ns = NS[1:-1]
    xml = (
        '<content xmlns="%s"><table><tr><td><p>\n=======\n|a  |b  |\n=======\n|1  |2  |\n=======\n</p></td></tr>'
        "</table></content>" % ns
    )
    el = ET.fromstring(xml)
    out = []
    _voci_grezze(el, out, True)
    assert [t for t, _ in out] == ["riga"] * 5 and out[1][1].startswith("|a")
    out = []
    _voci_grezze(el, out, False)
    assert [t for t, _ in out] == ["tabella"]
