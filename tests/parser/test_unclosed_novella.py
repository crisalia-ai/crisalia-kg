"""Tests for `parser.struttura`."""

import pytest

from parser.struttura import Costruttore

ESTREMI = {"tipo": "decreto-legge", "numero": 78, "anno": 2010, "data": "2010-05-31", "titolo": "Prova"}
INTRO = (
    "All'articolo 2, commi 222, della legge 23 dicembre 2009, n. 191, dopo il sedicesimo periodo sono inseriti "
    "i seguenti periodi: "
)
NOVELLA = (
    "\"Gli enti di previdenza inclusi tra le pubbliche amministrazioni di cui all'art. 1, comma 2, effettuano "
    "un censimento. "
    "La ricognizione e' effettuata con decreto del Ministero del lavoro, di concerto con il Ministro dell'economia "
    "e delle finanze."
)


def _doc(novella=NOVELLA):
    b = Costruttore("dl-2010-78")
    b.apri_articolo("8", "Art. 8.")
    b.comma_("9", "9.", INTRO + novella)
    b.comma_(
        "10", "10.", "Al fine di rafforzare la separazione fra indirizzo e gestione, e' inserita la seguente lettera."
    )
    return b.documento(ESTREMI, {"scelta": "akn"}, {"tipo": "completo"})


def test_la_versione_originale_si_chiude_a_fine_comma():
    art = _doc()["partizioni"][0]
    assert [n["id"] for n in art["figli"]] == ["dl-2010-78/art-8/co-9", "dl-2010-78/art-8/co-10"]
    assert "Ministro dell'economia e delle finanze." in art["figli"][0]["figli"][0]["testo"]
    assert "Al fine di rafforzare" not in art["figli"][0]["figli"][0]["testo"]


def test_la_chiusura_e_dichiarata_con_il_motivo_e_la_prova_della_versione_originale():
    dubbi = [d["cosa"] for d in _doc()["_interno"]["dubbi"] if "correzione dichiarata" in d["cosa"]]
    assert len(dubbi) == 1 and "2010-07-27" in dubbi[0] and "art_8__para_4" in dubbi[0]


def test_un_altra_fine_non_si_chiude():
    with pytest.raises(ValueError, match="novella non chiusa"):
        _doc(NOVELLA + " Un periodo in piu che nessuna voce conosce.")


def test_un_altra_fine_si_chiude_al_confine_con_dubbio():
    b = Costruttore("dl-2010-78")
    b.apri_articolo("8", "Art. 8.")
    b.comma_("9", "9.", INTRO + NOVELLA + " Un periodo in piu che nessuna voce conosce.", da_num=True)
    b.comma_(
        "10", "10.", "Al fine di rafforzare la separazione fra indirizzo e gestione, e' inserita la seguente lettera."
    )
    doc = b.documento(ESTREMI, {"scelta": "akn"}, {"tipo": "completo"})
    assert any("N1, correzione 1" in d["cosa"] for d in doc["_interno"]["dubbi"])
