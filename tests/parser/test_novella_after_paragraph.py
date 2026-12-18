"""Tests for `parser.schema`, `parser.struttura`."""

from parser.schema import valida
from parser.struttura import Costruttore

ESTREMI = {"tipo": "legge", "numero": 190, "anno": 2014, "data": "2014-12-23", "titolo": "Prova"}


def _atto(dopo_la_novella=None):
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_(
        "637",
        "637.",
        "Per realizzare le finalita' di cui ai commi 634, 635 e 636, sono apportate le seguenti modificazioni:",
    )
    b.lettera_(
        "b",
        "b)",
        "all'articolo 13 del decreto legislativo 18 dicembre 1997, n. 472, sono apportate le seguenti modificazioni:",
    )
    num = b.numero_("1", "1)", "al comma 1:")
    b.paragrafo("1.1) dopo la lettera a) e' inserita la seguente:", padre=num)
    b.paragrafo(
        "«a-bis) ad un nono del minimo se la regolarizzazione degli errori avviene entro il novantesimo giorno»;",
        padre=num,
    )
    b.paragrafo(dopo_la_novella or "1.2) dopo la lettera b) e' abrogata.", padre=num)
    return b


def _doc(b):
    return b.documento(ESTREMI, {"scelta": "akn"}, {"tipo": "completo"})


def test_la_novella_e_sorella_del_paragrafo_che_la_introduce():
    doc = _doc(_atto())
    num = doc["partizioni"][0]["figli"][0]["figli"][0]["figli"][0]
    assert [f["tipo"] for f in num["figli"]] == ["paragrafo", "novella", "paragrafo"]
    assert num["figli"][0]["testo"].endswith("è inserita la seguente:")
    assert num["figli"][1]["testo"].startswith("«a-bis)")
    assert not num["figli"][0]["figli"]


def test_lo_schema_non_trova_novelle_dentro_un_paragrafo():
    assert [e for e in valida(_doc(_atto())) if "annidamento" in e] == []


def test_novella_aperta_nella_riga_stessa_del_paragrafo_resta_come_prima():
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "Dopo il comma 2 e' inserito il seguente: \"2-bis. Il termine e' prorogato.\" ")
    doc = _doc(b)
    comma = doc["partizioni"][0]["figli"][0]
    assert [f["tipo"] for f in comma["figli"]] == ["novella"]
