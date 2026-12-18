"""Tests for `parser.lettori`, `parser.struttura`."""

import xml.etree.ElementTree as ET

from parser.lettori import akn
from parser.struttura import Costruttore

A = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"


class _Versione:
    data_espressione = "2026-10-03"

    def inseriti(self):
        return []


def _lettore():
    L = object.__new__(akn.LettoreAKN)
    L.atto = {"id": "x"}
    L.b = Costruttore("x")
    L.scelti = None
    L.sorgente, L.sorgente_scartata = [], []
    L.corrente = _Versione()
    L.vigenza_richiesta = None
    return L


def _articolo(corpo):
    return ET.fromstring('<article xmlns="%s" eId="art_1"><num>Art. 1.</num><heading/>%s</article>' % (A, corpo))


def test_rubrica_in_un_capoverso_a_se():
    L = _lettore()
    L._articolo(
        _articolo(
            "<paragraph><content><p>Finalita' e principi ( ((Direttiva 2013/59/Euratom)), articoli 1 e 5)</p></content>"
            "</paragraph>"
            '<paragraph eId="art_1__para_1"><num>1.</num><content><p>Il decreto stabilisce norme.</p></content></paragr'
            "aph>"
            '<paragraph eId="art_1__para_2"><num>2.</num><content><p>Secondo comma.</p></content></paragraph>'
        ),
        None,
    )
    art = L.b.art
    assert art["rubrica"].startswith("Finalita' e principi")
    assert [(f["tipo"], f["num"]) for f in art["figli"]] == [("comma", "1"), ("comma", "2")]


def test_rubrica_e_commi_nello_stesso_capoverso():
    L = _lettore()
    L._articolo(
        _articolo(
            "<paragraph><content><p>Comunicazione dei risultati (articolo 54).\n 1. I risultati sono trasmessi.\n"
            " 2. In caso di superamento si comunica.</p></content></paragraph>"
        ),
        None,
    )
    art = L.b.art
    assert art["rubrica"] == "Comunicazione dei risultati (articolo 54)."
    assert [(f["tipo"], f["num"]) for f in art["figli"]] == [("comma", "1"), ("comma", "2")]
    assert art["figli"][0]["testo"] == "I risultati sono trasmessi."


def test_capoverso_senza_numero_che_non_precede_il_comma_1():
    L = _lettore()
    L._articolo(
        _articolo("<paragraph><content><p>Il presente decreto entra in vigore domani.</p></content></paragraph>"), None
    )
    assert L.b.art.get("rubrica") is None


def _allegati(nomi):
    att = "".join(
        '<attachment><doc name="%s"><mainBody><p>Testo di %s.</p></mainBody></doc></attachment>' % (n, n) for n in nomi
    )
    return ET.fromstring('<akomaNtoso xmlns="%s"><act><attachments>%s</attachments></act></akomaNtoso>' % (A, att))


def test_allegati_dentro_un_allegato_e_parti_dello_stesso():
    L = _lettore()
    L._allegati(
        _allegati(
            [
                "Allegato I",
                "Allegato XIX",
                "Allegato XIX-articolo 1",
                "articolo 9",
                "Allegato XIX-Allegato 1",
                "Allegato XX",
            ]
        )
    )
    assert [a["num"] for a in L.b.allegati] == ["I", "XIX", "XX"]
    xix = L.b.allegati[1]
    parti = [f for f in xix["figli"] if f["tipo"] == "parte"]
    assert [f["num"] for f in parti] == ["1"]
    assert [f.get("testo") for f in parti[0]["figli"]] == ["Testo di Allegato XIX-Allegato 1."]
    testi = [f.get("testo") for f in xix["figli"]]
    assert "Testo di articolo 9." in testi


def test_allegato_che_continua_il_numero_resta_a_se():
    L = _lettore()
    L._allegati(_allegati(["Allegato III", "Allegato III-Allegato 3A"]))
    assert [a["num"] for a in L.b.allegati] == ["III", "3A"]


def test_rubrica_su_due_righe():
    L = _lettore()
    L._articolo(
        _articolo(
            "<paragraph><content><p>\n Modalita' di presentazione della domanda \n per il conseguimento della "
            "patente \n"
            "</p></content></paragraph>"
            '<paragraph eId="art_1__para_1"><num>1.</num><content><p>Ai fini del rilascio.</p></content></paragraph>'
        ),
        None,
    )
    art = L.b.art
    assert art["rubrica"] == "Modalita' di presentazione della domanda per il conseguimento della patente"
    assert [(f["tipo"], f["num"]) for f in art["figli"]] == [("comma", "1")]


def test_intestazione_di_articolo_non_e_rubrica_dell_allegato():
    L = _lettore()
    voci = [
        ("riga", "ALLEGATO XIX"),
        ("riga", "(articolo 72, comma 3)"),
        ("riga", "Articolo 1"),
        ("riga", "(Definizioni)"),
    ]
    etichetta, rubrica, resto = L._rubrica_allegato(voci)
    assert etichetta == "ALLEGATO XIX" and rubrica == "(articolo 72, comma 3)"
    assert resto[0] == ("riga", "Articolo 1")


def test_trattini_di_tabella_non_sono_apparato():
    testo, app, _ = akn.stacca_apparato(
        ["Tabella 1", "----------", "1 Per i vettori aerei: il numero.", "----------", "c. Nome del mittente"]
    )
    assert app == [] and len(testo) == 5
    testo, app, note = akn.stacca_apparato(
        ["Testo del comma.", "-------------", "AGGIORNAMENTO (3)", "Il D.Lgs. … ha disposto (con l'art. 2) …"]
    )
    assert testo == ["Testo del comma."] and app[1] == "AGGIORNAMENTO (3)" and note == {"3"}
    testo, app, _ = akn.stacca_apparato(["Testo.", "-------------", "Nota redazionale", "La modifica …"])
    assert testo == ["Testo."] and len(app) == 3


def test_elenco_numerato_lungo_con_righe_di_seguito_e_lettere():
    L = _lettore()
    L.b.apri_articolo("7", "Art. 7.")
    L._da_righe(
        [
            "1. Ai fini del decreto si intende per:",
            "1) «a»: prima voce;",
            "2) «b»: E = H · w",
            "dove:",
            "w e' il fattore;",
            "3) «c»: documento che descrive:",
            "a) lo scopo;",
            "b) la procedura;",
            "4) «d»: ultima voce.",
        ],
        {"eId": "art_7"},
    )
    art = L.b.art
    assert [(f["tipo"], f["num"]) for f in art["figli"]] == [("comma", "1")]
    co = art["figli"][0]
    assert [(f["tipo"], f["num"]) for f in co["figli"]] == [
        ("numero", "1"),
        ("numero", "2"),
        ("numero", "3"),
        ("numero", "4"),
    ]
    assert co["figli"][1]["testo"].endswith("dove:")
    assert [f["testo"] for f in co["figli"][1]["figli"]] == ["w e' il fattore;"]
    assert [f["testo"] for f in co["figli"][2]["figli"]] == ["a) lo scopo;", "b) la procedura;"]


def test_coda_del_comma_dopo_un_elenco():
    L = _lettore()
    L.b.apri_articolo("1", "Art. 1.")
    L._da_righe(
        [
            "1. Il datore di lavoro provvede:",
            "a) a valutare i rischi;",
            "b) a formare i lavoratori.",
            "Le disposizioni del presente comma si applicano anche ai dirigenti.",
        ],
        {"eId": "art_1"},
    )
    comma = L.b.art["figli"][0]
    assert [(f["tipo"], f.get("num")) for f in comma["figli"]][-1][0] == "paragrafo"
    assert comma["figli"][-1]["testo"].startswith("Le disposizioni")
