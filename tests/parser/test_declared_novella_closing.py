"""Tests for `parser.struttura`."""

import pytest

from parser.struttura import Costruttore

ESTREMI = {"tipo": "decreto-legge", "numero": 78, "anno": 2010, "data": "2010-05-31", "titolo": "Prova"}
INTRO = (
    "All'articolo 2, commi 222, della legge 23 dicembre 2009, n. 191, dopo il sedicesimo periodo sono inseriti "
    "i seguenti periodi: "
)
NOVELLA = (
    '"Gli enti di previdenza effettuano entro il 31 dicembre 2010 un censimento degli immobili. La ricognizione '
    "e' effettuata con decreto del Ministero del lavoro, di concerto con il Ministero dell'economia e delle finanze."
)


def _atto(atto_id, novella=NOVELLA, articolo="8"):
    b = Costruttore(atto_id)
    b.apri_articolo(articolo, "Art. %s." % articolo)
    b.comma_("9", "9.", INTRO + novella)
    b.comma_(
        "10", "10.", "Al fine di rafforzare la separazione fra indirizzo e gestione, e' inserita la seguente lettera."
    )
    b.comma_("11", "11.", "Le somme dei rimborsi sono riassegnate al fondo.")
    return b


def _documento(b):
    return b.documento(ESTREMI, {"scelta": "akn"}, {"tipo": "completo"})


def test_con_la_voce_la_novella_si_chiude_a_fine_comma():
    b = _atto("dl-2010-78")
    doc = _documento(b)
    art = doc["partizioni"][0]
    assert [n["id"] for n in art["figli"]] == [
        "dl-2010-78/art-8/co-9",
        "dl-2010-78/art-8/co-10",
        "dl-2010-78/art-8/co-11",
    ]
    assert [f["tipo"] for f in art["figli"][0]["figli"]] == ["novella"]
    assert "finanze." in art["figli"][0]["figli"][0]["testo"]
    assert "Al fine di rafforzare" not in art["figli"][0]["figli"][0]["testo"]


def test_la_chiusura_e_dichiarata_in_interno_con_il_motivo():
    doc = _documento(_atto("dl-2010-78"))
    dubbi = [d["cosa"] for d in doc["_interno"]["dubbi"] if "correzione dichiarata" in d["cosa"]]
    assert len(dubbi) == 1 and "motivo:" in dubbi[0] and "prova:" in dubbi[0]


def test_la_fine_si_riconosce_anche_con_uno_spazio_prima_del_punto():
    b = _atto("dl-2010-78", NOVELLA[:-1] + " .")
    art = _documento(b)["partizioni"][0]
    assert len(art["figli"]) == 3


def test_senza_la_voce_la_novella_non_chiusa_resta_un_errore():
    with pytest.raises(ValueError, match="novella non chiusa"):
        _documento(_atto("un-altro-atto"))


def test_con_la_voce_ma_un_altro_articolo_resta_un_errore():
    with pytest.raises(ValueError, match="novella non chiusa"):
        _documento(_atto("dl-2010-78", articolo="12"))


def test_con_la_voce_ma_la_fine_diversa_resta_un_errore():
    with pytest.raises(ValueError, match="novella non chiusa"):
        _documento(_atto("dl-2010-78", NOVELLA + " Un periodo in piu che la voce non conosce."))


def _atto_chiusura(atto_id, novella=NOVELLA, articolo="8"):
    b = Costruttore(atto_id)
    b.apri_articolo(articolo, "Art. %s." % articolo)
    b.comma_("9", "9.", INTRO + novella, da_num=True)
    b.comma_(
        "10", "10.", "Al fine di rafforzare la separazione fra indirizzo e gestione, e' inserita la seguente lettera."
    )
    b.comma_("11", "11.", "Le somme dei rimborsi sono riassegnate al fondo.")
    return b


def _dubbio_chiusura(b):
    return [d for d in _documento(b)["_interno"]["dubbi"] if "N1, correzione 1" in d["cosa"]]


def test_senza_la_voce_la_novella_si_chiude_al_confine_con_dubbio():
    assert len(_dubbio_chiusura(_atto_chiusura("un-altro-atto"))) == 1


def test_con_la_voce_ma_un_altro_articolo_si_chiude_al_confine_con_dubbio():
    assert len(_dubbio_chiusura(_atto_chiusura("dl-2010-78", articolo="12"))) == 1


def test_con_la_voce_ma_la_fine_diversa_si_chiude_al_confine_con_dubbio():
    assert (
        len(_dubbio_chiusura(_atto_chiusura("dl-2010-78", NOVELLA + " Un periodo in piu che la voce non conosce.")))
        == 1
    )
