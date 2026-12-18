"""Tests for `parser.struttura`."""

from parser.struttura import Costruttore


def _doc(b, atto="x"):
    return b.documento(
        {"tipo": "dl", "numero": 1, "anno": 2000, "data": "2000-01-01", "titolo": "Prova"},
        {"scelta": "docx"},
        {"tipo": "completo"},
    )


def _testi(nodi):
    return [n.get("testo") for n in nodi]


def test_frase_spezzata_unita():
    b = Costruttore("x")
    b.apri_allegato("4", "Allegato IV")
    b.paragrafo("i posti di lavoro devono poter essere evacuati rapidamente e in piena")
    b.paragrafo("sicurezza da parte dei lavoratori.")
    b.paragrafo("Le prove accertano le conoscenze relative alla normativa vigente e le competenze tecnico-")
    b.paragrafo("professionali.")
    doc = _doc(b)
    assert _testi(doc["allegati"][0]["figli"]) == [
        "i posti di lavoro devono poter essere evacuati rapidamente e in piena sicurezza da parte dei lavoratori.",
        "Le prove accertano le conoscenze relative alla normativa vigente e le competenze tecnico-professionali.",
    ]
    assert len(doc["_interno"]["paragrafi_uniti"]) == 2


def test_eccezioni():
    casi = [
        ("SANCISCE ACCORDO", "tra il Governo, le Regioni e le Province autonome"),
        ("MODULO 1. GIURIDICO - NORMATIVO", "sistema legislativo in materia di sicurezza"),
        ("in caso di esposizione del lavoratore ad agenti cancerogeni o mutageni", "o mutageni"),
        ("impiegati nei confronti dei rischi derivanti dal traffico circostante,", "b 2) al rischio di annegamento;"),
    ]
    for prima, dopo in casi:
        b = Costruttore("x")
        b.apri_allegato("1", "Allegato 1")
        b.paragrafo(prima)
        b.paragrafo(dopo)
        doc = _doc(b)
        assert _testi(doc["allegati"][0]["figli"]) == [prima, dopo], prima
        assert doc["_interno"]["paragrafi_uniti"] == []
        assert sum(doc["_interno"]["paragrafi_non_uniti"].values()) == 1
    b = Costruttore("x")
    b.apri_allegato("1", "Allegato 1")
    b.paragrafo("al risultato delle prove eseguite di cui al presente verbale, lo stato di funzionamento")
    q = b.paragrafo("lo stato di conservazione dell'impianto")
    q["etichetta_generata"] = "☐"
    doc = _doc(b)
    assert len(doc["allegati"][0]["figli"]) == 2


def test_accento_con_l_apostrofo_non_chiude():
    b = Costruttore("x")
    b.apri_allegato("9", "Allegato IX")
    b.paragrafo("Il segnalatore deve indossare o impugnare uno o piu'")
    b.paragrafo("elementi di riconoscimento adatti, come giubbotto, casco.")
    doc = _doc(b)
    assert _testi(doc["allegati"][0]["figli"]) == [
        "Il segnalatore deve indossare o impugnare uno o più elementi di riconoscimento adatti, come giubbotto, casco."
    ]


def test_unione_forzata_con_numero_in_mezzo():
    b = Costruttore("asr-2016-128")
    b.apri_allegato("4", "Allegato 4")
    b.paragrafo("tecniche di comunicazione, di gestione dei gruppi, di")
    b.paragrafo("1")
    b.paragrafo("negoziazione e di problem-solving.")
    doc = _doc(b)
    assert _testi(doc["allegati"][0]["figli"]) == [
        "tecniche di comunicazione, di gestione dei gruppi, di negoziazione e di problem-solving."
    ]
    assert doc["_interno"]["paragrafi_uniti"][0]["tolto"] == "1"
    assert doc["_interno"]["testo_fonte"]["asr-2016-128/all-4/par-1"]["testo"] == (
        "tecniche di comunicazione, di gestione dei gruppi, di 1 negoziazione e di problem-solving."
    )
    assert [(x["dove"], x["testo"], x["motivo"]) for x in doc["_interno"]["scartato"]] == [
        ("asr-2016-128/all-4/par-1", "1", "materiale_edizione")
    ]
