"""Tests for `parser.rendi`, `parser.schema`, `parser.struttura` and other modules."""

import pytest

from parser.rendi import in_markdown
from parser.schema import itera, pacchetto, valida
from parser.struttura import Costruttore


def _doc(b):
    return b.documento(
        {"tipo": "dl", "numero": 1, "anno": 2000, "data": "2000-01-01", "titolo": "Prova"},
        {"scelta": "akn"},
        {"tipo": "completo"},
    )


def _ids(doc):
    return [n["id"] for n, _, _ in itera(doc)]


def test_novella_attraverso_le_partizioni():
    b = Costruttore("x")
    b.apri_articolo("26", "Art. 26.")
    b.comma_(
        "1", "1.", "L'art. 393 del decreto è sostituito dal seguente: \"Art. 393 (Commissione). - 1. È composta da:"
    )
    b.lettera_("a", "a)", "cinque funzionari;")
    b.lettera_("b", "b)", "il direttore.")
    b.comma_("2", "2.", 'Per ogni rappresentante è designato un supplente.".')
    b.comma_("2", "2.", "L'art. 394 è soppresso.")
    doc = _doc(b)
    assert _ids(doc) == ["x/art-26", "x/art-26/co-1", "x/art-26/co-1/nov-1", "x/art-26/co-2"]
    co1 = doc["partizioni"][0]["figli"][0]
    assert co1["testo"] == "L'art. 393 del decreto è sostituito dal seguente:"
    nov = co1["figli"][0]
    assert nov["testo"].split("\n") == [
        '"Art. 393 (Commissione). - 1. È composta da:',
        "a) cinque funzionari;",
        "b) il direttore.",
        '2. Per ogni rappresentante è designato un supplente.".',
    ]
    assert doc["_interno"]["novelle"][0]["id"] == "x/art-26/co-1/nov-1"
    assert not valida(doc)
    md = in_markdown(pacchetto(doc))
    assert '> "Art. 393 (Commissione). - 1. È composta da:\n>\n> a) cinque funzionari;' in md


def test_novella_alla_riga_dopo_e_capoversi_con_virgolette():
    b = Costruttore("x")
    b.apri_articolo("36", "Art. 36.")
    b.comma_("29", "29.", "Nel testo unico sono apportate le seguenti modificazioni:")
    b.lettera_("a", "a)", "nell'articolo 54:")
    b.numero_("1", "1)", "dopo il comma 1 sono inseriti i seguenti:")
    b.comma_(None, None, '"1-bis. Concorrono a formare il reddito, se:')
    b.lettera_("a", "a)", "sono realizzate mediante cessione;")
    b.paragrafo('"1-ter. Si considerano plusvalenza la differenza.')
    b.paragrafo('1-quater. Concorrono i corrispettivi.";')
    b.numero_("2", "2)", 'nel comma 5, dopo il primo periodo, è inserito il seguente: "Le spese sono deducibili.";')
    b.lettera_("b", "b)", "nell'articolo 17 è inserita la seguente lettera.")
    doc = _doc(b)
    assert _ids(doc) == [
        "x/art-36",
        "x/art-36/co-29",
        "x/art-36/co-29/lett-a",
        "x/art-36/co-29/lett-a/num-1",
        "x/art-36/co-29/lett-a/num-1/nov-1",
        "x/art-36/co-29/lett-a/num-2",
        "x/art-36/co-29/lett-b",
    ]
    nov = doc["partizioni"][0]["figli"][0]["figli"][0]["figli"][0]["figli"][0]
    assert nov["testo"].count("\n") == 3 and nov["testo"].endswith('corrispettivi.";')
    assert doc["partizioni"][0]["figli"][0]["figli"][0]["figli"][1]["testo"].endswith('"Le spese sono deducibili.";')


def test_virgolette_non_chiuse_in_una_riga():
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", 'Al comma 2 è aggiunto il seguente periodo: "Le comunicazioni sono trasmesse. ((...))')
    doc = _doc(b)
    co = doc["partizioni"][0]["figli"][0]
    assert co["figli"] == [] and co["testo"].endswith("trasmesse. ((...))")
    assert any("virgolette aperte e non chiuse" in d["cosa"] for d in doc["_interno"]["dubbi"])


def test_novella_non_chiusa_su_piu_righe_si_ferma():
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "L'articolo 5 è sostituito dal seguente: \"Art. 5. - 1. Uno.")
    b.comma_("2", "2.", "Due.")
    with pytest.raises(ValueError, match="novella non chiusa"):
        b.apri_articolo("2", "Art. 2.")


def test_dubbi_dentro_la_novella():
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "L'articolo 5 è sostituito dal seguente: \"Art. 5. - 1. Uno.")
    b.comma_("2", "2.", "Due.")
    b.dubbio("art_1", "comma «3.» separato")
    b.comma_("3", "3.", 'Tre.".')
    doc = _doc(b)
    assert not doc["_interno"]["dubbi"]
    assert doc["_interno"]["novelle"][0]["dubbi_di_lettura"] == [{"dove": "art_1", "cosa": "comma «3.» separato"}]


def test_confine_del_comma_marcato():
    b = Costruttore("x")
    b.apri_articolo("37", "Art. 37.")
    b.comma_("18", "18.", "All'articolo 35 sono inseriti i seguenti: \"15-bis. Testo inserito;")
    b.lettera_("c", "c)", "LETTERA SOPPRESSA DALLA L. 4 AGOSTO 2006, N. 248")
    b.confine("art_37__para_19")
    b.comma_("19", "19.", "Il comma dell'atto.")
    doc = _doc(b)
    assert _ids(doc) == ["x/art-37", "x/art-37/co-18", "x/art-37/co-18/nov-1", "x/art-37/co-19"]
    assert any("chiusa lì" in d["cosa"] for d in doc["_interno"]["dubbi"])


def test_chiusura_a_inizio_riga():
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "L'articolo 5 è sostituito dal seguente: \"Art. 5. - 1. Uno.")
    b.paragrafo('".')
    b.comma_("2", "2.", "Il secondo comma dell'atto.")
    doc = _doc(b)
    assert _ids(doc) == ["x/art-1", "x/art-1/co-1", "x/art-1/co-1/nov-1", "x/art-1/co-2"]


def test_etichetta_nuda_dopo_la_soppressione():
    from parser.vigenza import _senza_etichette_nude

    assert _senza_etichette_nude('"15-bis. Testo;\nb) altro;\nc)".') == ('"15-bis. Testo;\nb) altro;".', ["c)"])
    assert _senza_etichette_nude("a) uno;\nb) due.") == ("a) uno;\nb) due.", [])


def test_citazione_strutturale_chiusa_nella_partizione():
    b = Costruttore("x")
    b.apri_articolo("21", "Art. 21.")
    b.comma_(
        "5",
        "5.",
        "All'articolo 16, dopo il comma 1, è aggiunto il seguente: \"1-bis. In caso di omesso "
        'pagamento si applica la sanzione.".',
    )
    b.comma_(
        "6",
        "6.",
        'All\'articolo 1, dopo le parole: "degli uffici", sono inserite le seguenti "e allo stato di previsione".',
    )
    doc = _doc(b)
    co5, co6 = doc["partizioni"][0]["figli"]
    assert co5["testo"] == "All'articolo 16, dopo il comma 1, è aggiunto il seguente:"
    assert co5["figli"][0]["tipo"] == "novella" and co5["figli"][0]["testo"].startswith('"1-bis. In caso')
    assert co5["figli"][0]["testo"].endswith('".')
    assert co6["figli"] == [] and co6["testo"].endswith('"e allo stato di previsione".')
    assert doc["_interno"]["novelle"][0]["chiusa_nella_partizione"] is True


def test_testo_dopo_la_novella_chiusa():
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", 'Il comma 3 è sostituito dal seguente: "3. Testo nuovo."; e il comma 4 è abrogato.')
    doc = _doc(b)
    co = doc["partizioni"][0]["figli"][0]
    assert [f["tipo"] for f in co["figli"]] == ["novella", "paragrafo"]
    assert co["figli"][0]["testo"] == '"3. Testo nuovo.";'
    assert co["figli"][1]["testo"] == "e il comma 4 è abrogato."


def test_citazione_di_un_comma_senza_numero():
    b = Costruttore("x")
    b.apri_articolo("2", "Art. 2.")
    b.comma_(
        "1",
        "1.",
        "All'articolo 2233 del codice civile, il terzo comma è sostituito dal seguente: \"Sono "
        'nulli i patti conclusi.".',
    )
    b.comma_(
        "2",
        "2.",
        'All\'articolo 13, comma 1, le parole: "trenta giorni" sono sostituite dalle seguenti: "sessanta giorni".',
    )
    b.comma_("3", "3.", 'Al comma 2 è aggiunto, in fine, il seguente periodo: "Le comunicazioni sono trasmesse.".')
    b.comma_("4", "4.", 'Nel decreto, il numero "20", ovunque ricorra, è sostituito dal seguente: "16".')
    doc = _doc(b)
    co1, co2, co3, co4 = doc["partizioni"][0]["figli"]
    assert [f["tipo"] for f in co1["figli"]] == ["novella"]
    assert co2["figli"] == [] and co3["figli"] == [] and co4["figli"] == []


def test_novella_di_un_titolo():
    import re

    from parser.config import carica

    c = carica()["novelle"]
    for si in (
        "Titolo II DISPOSlZIONI PARTICOLARI",
        "CAPO III Disposizioni finali",
        "Allegato 2 Requisiti",
        "Allegato A Elenco",
        "Sezione 3 Formazione",
    ):
        assert re.match(c["etichetta_strutturale"], si), si
    for no in (
        "titolare del trattamento",
        "capoverso",
        "sezioni unite",
        "allegato al presente decreto",
        "Titolo di studio",
        "Capo dello Stato",
    ):
        assert not re.match(c["etichetta_strutturale"], no), no
    assert re.search(c["introduttore_strutturale"], "il titolo II è sostituito dal seguente:")


def test_sostituzione_di_parole_con_etichetta_resta_nel_testo():
    import re

    from parser.struttura import Costruttore

    t = 'All\'articolo 5 le parole: "Capo III" sono sostituite dalle seguenti: "Capo IV".'
    m = re.search(r'(")Capo IV', t)
    assert not Costruttore._strutturale(t, 0, m)
    t2 = 'L\'intestazione del titolo II è sostituita dalla seguente: "Titolo II DISPOSIZIONI PARTICOLARI".'
    m2 = re.search(r'(")Titolo II DISP', t2)
    assert Costruttore._strutturale(t2, 0, m2)


def test_novella_articolo_intero_chiusa_dalle_virgolette_tiene_i_suoi_commi():
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "L'articolo 5 \u00e8 sostituito dal seguente: \"Art. 5. - 1. Uno.", da_num=True)
    b.comma_("2", "2.", 'Due."')
    doc = _doc(b)
    art = doc["partizioni"][0]
    assert [n["id"] for n in art["figli"]] == ["x/art-1/co-1"]
    (nov,) = art["figli"][0]["figli"]
    assert nov["tipo"] == "novella" and "2. Due." in nov["testo"]


def test_novella_articolo_intero_non_chiusa_non_si_chiude_al_comma_seguente_neppure_con_il_num():
    b = Costruttore("x")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "L'articolo 5 \u00e8 sostituito dal seguente: \"Art. 5. - 1. Uno.", da_num=True)
    b.comma_("2", "2.", "Due.")
    with pytest.raises(ValueError, match="novella non chiusa"):
        b.apri_articolo("2", "Art. 2.")
    assert "novelle_chiuse_al_confine" not in b.interno
