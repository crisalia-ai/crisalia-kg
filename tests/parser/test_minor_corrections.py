"""Tests for `parser.costruisci`, `parser.rendi`, `parser.schema` and other modules."""

import pytest

from parser.costruisci import partizioni_senza_contenuto
from parser.rendi import in_markdown
from parser.schema import pacchetto, valida
from parser.struttura import Costruttore


def _doc(b):
    return b.documento(
        {"tipo": "dl", "numero": 1, "anno": 2000, "data": "2000-01-01", "titolo": "Prova"},
        {"scelta": "akn"},
        {"tipo": "completo"},
    )


def _novella():
    b = Costruttore("x")
    b.apri_articolo("26", "Art. 26.")
    b.comma_("1", "1.", "L'art. 393 è sostituito dal seguente: \"Art. 393. - 1. È composta da:")
    b.lettera_("a", "a)", "cinque funzionari;")
    b.comma_("2", "2.", 'Per ogni rappresentante è designato un supplente.".')
    return _doc(b)


def test_novella_in_capoversi_nel_pacchetto():
    doc = _novella()
    p = pacchetto(doc)
    nov = p["partizioni"][0]["figli"][0]["figli"][0]
    assert nov["testo"] is None
    assert [(f["id"], f["testo"]) for f in nov["figli"]] == [
        ("x/art-26/co-1/nov-1/par-1", '"Art. 393. - 1. È composta da:'),
        ("x/art-26/co-1/nov-1/par-2", "a) cinque funzionari;"),
        ("x/art-26/co-1/nov-1/par-3", '2. Per ogni rappresentante è designato un supplente.".'),
    ]
    assert valida(p) == []
    nov_int = doc["partizioni"][0]["figli"][0]["figli"][0]
    assert "\n" in nov_int["testo"] and nov_int["figli"] == []
    assert in_markdown(doc) == in_markdown(p)
    assert '> "Art. 393. - 1. È composta da:\n>\n> a) cinque funzionari;' in in_markdown(p)
    assert pacchetto(p) == p


def test_dentro_la_novella_solo_capoversi():
    p = pacchetto(_novella())
    nov = p["partizioni"][0]["figli"][0]["figli"][0]
    nov["figli"].append({"tipo": "tabella", "num": "1", "figli": [], "celle": [["a"]], "id": nov["id"] + "/tab-1"})
    assert any("annidamento" in e for e in valida(p))


def test_valida_rifiuta_le_novelle_malformate():
    doc = _novella()
    nov = doc["partizioni"][0]["figli"][0]["figli"][0]
    nov["figli"] = [{"tipo": "paragrafo", "num": "1", "figli": [], "testo": "x", "id": nov["id"] + "/par-1"}]
    assert any("testo e capoversi insieme" in e for e in valida(doc))
    with pytest.raises(ValueError):
        pacchetto(doc)
    doc = _novella()
    nov = doc["partizioni"][0]["figli"][0]["figli"][0]
    nov["testo"] = nov["testo"] + "\n))"
    assert any("solo di «((» o «))»" in e for e in valida(doc))
    nov["testo"] = None
    assert any("senza testo e senza capoversi" in e for e in valida(doc))


def test_foglia_vuota_elencata_con_la_modifica():
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "Testo.")
    doc = _doc(b)
    co = doc["partizioni"][0]["figli"][0]
    co["testo"] = None
    co["vigenza"] = {
        "stato": "vigente",
        "data_testo": None,
        "abrogato_da": None,
        "modifiche": [{"tipo": "parte soppressa", "data": "2023-01-18", "abrogato_da": None}],
    }
    partizioni_senza_contenuto(doc)
    v = doc["_interno"]["partizioni_senza_contenuto"]
    assert [(x["id"], x["tipo"], x["motivi"]) for x in v] == [
        ("x/art-1/co-1", "comma", ["parte soppressa (data 2023-01-18)"])
    ]


def test_foglie_escluse_dall_elenco():
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "Testo.")
    b.comma_("2", "2.", "Testo.")
    doc = _doc(b)
    art = doc["partizioni"][0]
    art["figli"][0]["testo"] = None
    art["figli"][0]["figli"] = [
        {"tipo": "lettera", "num": "a", "figli": [], "testo": "a) testo", "id": "x/art-1/co-1/lett-a"}
    ]
    art["figli"][1]["testo"] = None
    art["vigenza"] = {"stato": "abrogato", "data_testo": None, "abrogato_da": None}
    partizioni_senza_contenuto(doc)
    assert doc["_interno"]["partizioni_senza_contenuto"] == []
