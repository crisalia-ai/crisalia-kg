"""Tests for `parser.struttura`."""

import pytest

from parser.struttura import Costruttore

ESTREMI = {"tipo": "decreto-legge", "numero": 1, "anno": 2020, "data": "2020-01-01", "titolo": "Prova"}
Q = "«"
QC = "»"


def _doc(b):
    return b.documento(ESTREMI, {"scelta": "akn"}, {"tipo": "completo"})


def _atto(testo_comma1, seguenti, da_num=True):
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", testo_comma1, da_num=da_num)
    for k, t in enumerate(seguenti, 2):
        b.comma_(str(k), "%d." % k, t)
    return b


def _errore(b):
    with pytest.raises(ValueError, match="novella non chiusa"):
        _doc(b)
    assert "novelle_chiuse_al_confine" not in b.interno
    assert not [d for d in b.interno["dubbi"] if "N1, correzione 1" in d["cosa"]]


def _chiusa_con_dubbio(b, n_commi):
    doc = _doc(b)
    art = doc["partizioni"][0]
    assert [n["id"] for n in art["figli"]] == ["x/art-1/co-%d" % k for k in range(1, n_commi + 1)]
    (nov,) = art["figli"][0]["figli"]
    assert nov["tipo"] == "novella" and "Due." not in nov["testo"]
    assert art["figli"][1]["testo"] == "Due."
    assert len([d for d in doc["_interno"]["dubbi"] if "N1, correzione 1" in d["cosa"]]) == 1
    return doc


@pytest.mark.parametrize(
    "intestazione",
    [
        "Art 5. - 1. Uno.",
        "ART. 5. - 1. Uno.",
        "art. 5. - 1. Uno.",
        "Art. 5 (Rubrica). - 1. Uno.",
        "ARTICOLO 5. - 1. Uno.",
        "Articolo 282 - 1. Uno.",
        "Art. 5-bis - 1. Uno.",
        "Art. unico. - 1. Uno.",
        "ART. UNICO - 1. Uno.",
    ],
)
def test_a1_intestazione_di_articolo_in_ogni_forma_non_si_chiude_al_comma_seguente(intestazione):
    _errore(_atto("Al decreto e' aggiunto il seguente: " + Q + intestazione, ["Due.", "Tre."]))


def test_a1_capo_con_suffisso_non_si_chiude_al_comma_seguente():
    _errore(_atto("Al decreto e' aggiunto il seguente: " + Q + "Capo II-bis - Disposizioni varie 1. Uno.", ["Due."]))


@pytest.mark.parametrize(
    "citazione",
    [
        "art 3 della legge n. 1 si applica.",
        "art. 3 della legge n. 1 si applica.",
        "articolo 3 della legge n. 1 si applica.",
    ],
)
def test_a1_falso_positivo_una_citazione_senza_terminatore_non_e_un_intestazione(citazione):
    _chiusa_con_dubbio(_atto("All'articolo 5, il comma 2 e' sostituito dal seguente: " + Q + citazione, ["Due."]), 2)


@pytest.mark.parametrize(
    "testa",
    [
        "13-bis (Procedure di selezione). - 1. Uno.",
        "303. (Differenze di trattamento). - 1. Uno.",
        "5-ter (Rubrica) - 1. Uno.",
    ],
)
def test_a2_articolo_senza_art_non_si_chiude_al_comma_seguente(testa):
    _errore(
        _atto(
            "Al decreto e' aggiunto il seguente: " + Q + testa,
            ["I posti sono ripartiti.", "La valutazione e' effettuata."],
        )
    )


def test_a2_falso_positivo_doppie_parentesi_di_normattiva():
    _chiusa_con_dubbio(
        _atto(
            "All'articolo 5, il comma 2 e' sostituito dal seguente: "
            + Q
            + "2. ((Il termine e' prorogato)) - salvo proroga.",
            ["Due."],
        ),
        2,
    )


def test_a3_dopo_l_articolo_sono_inseriti_i_seguenti():
    _errore(_atto("Dopo l'articolo 5, e' inserito il seguente: " + Q + "5-bis. Uno.", ["Due."]))


def test_a3_s1_l_articolo_e_sostituito_con_la_citazione_dell_atto_che_ha_virgole():
    _errore(
        _atto(
            "L'articolo 3 del decreto legislativo 30 marzo 2001, n. 165, e' sostituito dal seguente: " + Q + "1. Uno.",
            ["Due."],
        )
    )


def test_a3_s2_stessa_frase_senza_virgole():
    _errore(
        _atto(
            "L'articolo 3 del decreto legislativo n. 165 del 2001 e' sostituito dal seguente: " + Q + "1. Uno.",
            ["Due."],
        )
    )


def test_a3_l_articolo_con_lettera_davanti_nel_comma_sostituito():
    _errore(
        _atto(
            "b) l'articolo 104 della legge 27 dicembre 2019, n. 160, e' sostituito dal seguente: " + Q + "1. Uno.",
            ["Due."],
        )
    )


def test_a3_s3_un_comma_nominato_altrove_nella_frase_non_spegne_la_regola():
    _errore(
        _atto(
            "Dopo l'articolo 5 della legge n. 241 del 1990, come modificato dal comma 2, e' inserito il seguente: "
            + Q
            + "5-bis. Uno.",
            ["Due."],
        )
    )


def test_a3_s4_gli_articoli_sono_sostituiti_dai_seguenti():
    _errore(
        _atto("Gli articoli 3 e 4 della legge n. 10 del 1991 sono sostituiti dai seguenti: " + Q + "3. Uno.", ["Due."])
    )


@pytest.mark.parametrize(
    "intro",
    [
        "All'articolo 5, dopo il comma 2, e' inserito il seguente: ",
        "All'articolo 5, dopo la lettera b), e' inserita la seguente: ",
        "Il comma 102 dell'articolo 3 della legge 24 dicembre 2007, n. 244, e' sostituito dal seguente: ",
        "L'articolo 3, comma 2, della legge n. 10 del 1991, e' sostituito dal seguente: ",
        "All'articolo 5, il comma 2 e' sostituito dal seguente: ",
    ],
)
def test_a3_non_scatta_se_l_oggetto_e_un_comma_una_lettera_o_un_numero(intro):
    _chiusa_con_dubbio(_atto(intro + Q + "Uno, due e tre.", ["Due."]), 2)


def test_a3_dopo_la_sezione_di_un_elenco_senza_numero_non_e_un_articolo():
    _chiusa_con_dubbio(
        _atto(
            "L'allegato A e' cosi' modificato: al punto I, dopo la sezione nei Paesi Bassi viene inserita la "
            "seguente sezione: " + Q + "in Austria: formazione di base.",
            ["Due."],
        ),
        2,
    )


def test_a3_dopo_il_capo_con_numero_romano_e_un_articolato_intero():
    _errore(_atto("Dopo il Capo II e' inserito il seguente: " + Q + "Uno.", ["Due."]))


def test_a3_frase_assente_non_e_ignorata_in_silenzio():
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "All'articolo 5, il comma 2 e' sostituito dal seguente: " + Q + "2. Uno.", da_num=True)
    b._guarda_ultimo()
    assert b.novella is not None
    b.novella["frase"] = ""
    b.comma_("2", "2.", "Due.")
    doc = _doc(b)
    assert [n["id"] for n in doc["partizioni"][0]["figli"]] == ["x/art-1/co-1", "x/art-1/co-2"]
    assert any("frase introduttiva" in d["cosa"] and "A3" in d["cosa"] for d in doc["_interno"]["dubbi"])


def test_a4_articolo_annidato_dentro_la_novella_di_un_comma():
    t = (
        "b) il comma 8 e' sostituito dal seguente: "
        + Q
        + "8. L'articolo 199 del decreto legislativo 3 aprile 2006, n. 152, "
        "e' sostituito dal seguente: " + Q + "Art. 199 (Societa' fiduciarie). - 1. Uno."
    )
    _errore(_atto(t, ["Le societa' fiduciarie comunicano.", "Il Ministero provvede" + QC]))


def test_a4_articolo_annidato_scritto_senza_art():
    t = (
        "l'elenco e' sostituito dal seguente: "
        + Q
        + "8. Il comma 3 e' sostituito dal seguente: "
        + Q
        + "13-bis (Procedure). - 1. Uno."
    )
    _errore(_atto(t, ["Due."]))


def test_a4_conta_solo_quello_che_sta_prima_della_riga_k_piu_uno():
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_(
        "1",
        "1.",
        "Al comma 3, dopo il primo periodo, e' inserito il seguente: " + Q + "Il prefetto provvede.",
        da_num=True,
    )
    b.comma_("2", "2.", "L'articolo 7 e' sostituito dal seguente: " + Q + "Art. 7 (Rubrica). - 1. Uno." + QC)
    doc = _doc(b)
    art = doc["partizioni"][0]
    assert [n["id"] for n in art["figli"]] == ["x/art-1/co-1", "x/art-1/co-2"]
    assert art["figli"][0]["figli"][0]["testo"].endswith("provvede.")
    assert len([d for d in doc["_interno"]["dubbi"] if "N1, correzione 1" in d["cosa"]]) == 1


def test_a4_falso_positivo_intestazione_citata_come_parole():
    _chiusa_con_dubbio(
        _atto(
            "All'articolo 5, il comma 2 e' sostituito dal seguente: "
            + Q
            + "2. Le parole "
            + Q
            + "Art. 3 (Ambito)"
            + QC
            + " sono soppresse.",
            ["Due."],
        ),
        2,
    )


def test_a4_falso_positivo_la_parola_citata_dentro_una_frase_non_e_un_articolo():
    _chiusa_con_dubbio(
        _atto(
            "All'articolo 5, la lettera a) e' sostituita dalla seguente: "
            + Q
            + "a) gli importi di cui al "
            + Q
            + "1. (tabella) - "
            + QC
            + " restano.",
            ["Due."],
        ),
        2,
    )


def test_novella_di_comma_con_k_piu_uno_si_chiude_con_dubbio_prima_del_comma_seguente():
    b = _atto(
        "All'articolo 66, il comma 102 dell'articolo 3 della legge 24 dicembre 2007, n. 244, e' sostituito "
        "dal seguente: " + Q + "Per gli anni 2010 e 2011, le amministrazioni provvedono.",
        ["Sono abrogati i commi 103 e 104.", "Tre."],
    )
    doc = _doc(b)
    art = doc["partizioni"][0]
    assert [n["id"] for n in art["figli"]] == ["x/art-1/co-1", "x/art-1/co-2", "x/art-1/co-3"]
    (nov,) = art["figli"][0]["figli"]
    assert nov["testo"].endswith("provvedono.") and "abrogati" not in nov["testo"]
    assert art["figli"][1]["testo"] == "Sono abrogati i commi 103 e 104."
    dubbi = [d["cosa"] for d in doc["_interno"]["dubbi"] if "N1, correzione 1" in d["cosa"]]
    assert len(dubbi) == 1 and "«2.»" in dubbi[0]


def test_novella_senza_num_della_fonte_resta_errore():
    _errore(
        _atto(
            "All'articolo 66, dopo il comma 3, e' inserito il seguente: " + Q + "3-bis. Provvedono.",
            ["Due."],
            da_num=False,
        )
    )


def test_caso_articolo_13_bis_senza_art_dentro_una_lettera():
    t = (
        "c) al Capo II-bis, dopo l'articolo 13, sono inseriti i seguenti: "
        + Q
        + "13-bis (Procedure di assunzione). - 1. Uno."
    )
    _errore(_atto(t, ["I posti sono ripartiti.", "La valutazione e' effettuata."]))


def test_caso_comma_sostituito_con_articolo_annidato_e_una_sola_chiusura():
    t = (
        "b) il comma 8 e' sostituito dal seguente: "
        + Q
        + "8. L'articolo 199 e' sostituito dal seguente: "
        + Q
        + "Art. 199 (Societa' fiduciarie). - 1. Uno."
    )
    _errore(_atto(t, ["Le societa' fiduciarie comunicano.", "Il Ministero provvede." + QC]))


def test_caso_lettera_di_parole_non_chiusa_con_articolo_nel_suo_spazio():
    t = (
        "o) al numero 3), la frase e' sostituita dalla seguente: "
        + Q
        + "i piani sono approvati; p) l'articolo 143 e' sostituito "
        "dal seguente: " + Q + "Articolo 143 (Piano paesaggistico). - 1. Uno."
    )
    _errore(_atto(t, ["Le regioni approvano."]))


def test_caso_lettera_non_chiusa_con_articolo_sostituito_dentro():
    t = (
        "all'articolo 77, comma 4, la lettera a) e' sostituita dalla seguente: "
        + Q
        + "a) mantiene i requisiti; i) l'articolo 115 "
        "e' sostituito dal seguente: " + Q + "Art. 115 (Requisiti). - 1. Uno."
    )
    _errore(_atto(t, ["Qualora il requisito manchi, si provvede."]))
