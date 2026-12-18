"""Tests for `parser.lacune`."""

import pytest

from parser import lacune as L

RINVIO = ["articolo", "comma", "punto"]


def test_segmento_comma_e_coda():
    cit = (
        "7. I registri sono custoditi. 8. Il datore di lavoro, in caso di esposizione ad agenti cancerogeni, oltre a "
        "quanto previsto ai commi da 1 a 7: a) consegna il registro; b) consegna copia ai sensi del comma 4. "
        "9. I modelli sono determinati."
    )
    akn = "Il datore di lavoro, in caso di esposizione ad agenti cancerogeni o mutageni"
    pr = L.segmento_comma(cit, "8", [k for k, _, _ in L.parole(akn)][:4], RINVIO)
    assert pr.startswith("Il datore") and pr.endswith("comma 4.")
    coda, k = L.coda(akn, pr, 0.8, 3)
    assert coda.startswith(", oltre a quanto")
    alinea, lettere = L.dividi_lettere(coda)
    assert alinea == ", oltre a quanto previsto ai commi da 1 a 7:"
    assert lettere == [("a", "consegna il registro;"), ("b", "consegna copia ai sensi del comma 4.")]
    assert L.nella_seconda_fonte(
        pr,
        k,
        "esposizione ad agenti cancerogeni, oltre a quanto previsto ai commi da 1 a "
        "7: a) consegna il re-gistro; b) consegna copia ai sensi del comma 4.",
        3,
    )
    assert not L.nella_seconda_fonte(pr, k, "esposizione ad agenti cancerogeni, oltre a quanto previsto", 3)


def test_lettere_su_righe_proprie():
    cit = (
        "8. Il datore di lavoro, in caso di esposizione, oltre a quanto previsto:\na) consegna il registro;\n"
        "b) consegna copia.\n9. I modelli sono determinati."
    )
    pr = L.segmento_comma(cit, "8", ["il", "datore", "di", "lavoro"], RINVIO)
    assert pr.endswith("b) consegna copia.")
    alinea, lettere = L.dividi_lettere(L.coda("Il datore di lavoro, in caso di esposizione", pr, 0.8, 3)[0])
    assert alinea == ", oltre a quanto previsto:" and [x for x, _ in lettere] == ["a", "b"]


def test_rinvio_non_e_un_comma():
    cit = "7. La valutazione è fatta dal servizio di cui all'articolo 8. In ogni caso il datore aggiorna.\n Art. 9."
    pr = L.segmento_comma(cit, "7", ["la", "valutazione", "e", "fatta"], RINVIO)
    assert pr.endswith("il datore aggiorna.")
    coda, _ = L.coda("La valutazione è fatta dal servizio di cui all'articolo", pr, 0.8, 3)
    assert coda == " 8. In ogni caso il datore aggiorna."


def test_sostituzione_parole():
    vecchio = "Il responsabile deve possedere attitudini e capacita' adeguate."
    istr = (
        "3. Al comma 8 le parole: «attitudini e capacita' adeguate» sono sostituite dalle seguenti: «le capacita' "
        "e i requisiti di cui all'articolo 8-bis»."
    )
    pr = L.sostituisci_parole(vecchio, istr, "«(?P<vecchie>[^»]+)»[^«]*«(?P<nuove>[^»]+)»")
    assert pr == "Il responsabile deve possedere le capacita' e i requisiti di cui all'articolo 8-bis."
    assert (
        L.coda("Il responsabile deve possedere le capacità e i requisiti di cui all'articolo", pr, 0.8, 3)[0]
        == " 8-bis."
    )


def test_coda_rifiuta_testi_diversi():
    with pytest.raises(ValueError):
        L.coda("Tutt'altro testo che non c'entra niente con questo comma", "Il datore di lavoro consegna.", 0.8, 3)
