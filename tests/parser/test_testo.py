"""Tests for `parser.testo`, `parser.struttura`, `parser.lettori.akn` and other modules."""

import pytest

from parser.testo import forme_escluse, normalizza_accenti


@pytest.mark.parametrize(
    "prima,dopo,n",
    [
        ("le attivita' soggette", "le attività soggette", 1),
        ("il lavoratore e' tenuto", "il lavoratore è tenuto", 1),
        ("E' vietato", "È vietato", 1),
        ("perche' e poiche' e affinche'", "perché e poiché e affinché", 3),
        ("nonche' sicche' finche' purche' benche' giacche'", "nonché sicché finché purché benché giacché", 6),
        ("ventitre' e trentatre'", "ventitré e trentatré", 2),
        ("PERCHE' E' VIETATO", "PERCHÉ È VIETATO", 2),
        ("puo' essere, cosi' come, piu' di", "può essere, così come, più di", 3),
        ("la virtu'.", "la virtù.", 1),
        ("un po' di tempo", "un po' di tempo", 0),
        ("dell'articolo e l' art. 3", "dell'articolo e l' art. 3", 0),
        ("quell'attivita' insalubre", "quell'attività insalubre", 1),
        ("la voce 'datore di lavoro' e' definita", "la voce 'datore di lavoro' è definita", 1),
        ("attivita’ con apostrofo tipografico", "attività con apostrofo tipografico", 1),
        ("ne' il datore ne' il dirigente", "né il datore né il dirigente", 2),
        ("per se' stesso, de' lavoratori", "per sé stesso, de' lavoratori", 1),
        ("Ne' il datore", "Né il datore", 1),
        ("NE' IL DATORE", "NÉ IL DATORE", 1),
        ("", "", 0),
    ],
)
def test_normalizza_accenti(prima, dopo, n):
    assert normalizza_accenti(prima) == (dopo, n)


def test_forme_escluse_contate():
    c = forme_escluse("ne' il datore ne' il dirigente, de' lavoratori, per se' stesso; e' vietato")
    assert c == {"de'": 1}


def test_eccezione_alle_forme(monkeypatch):
    import parser.testo as testo

    monkeypatch.setattr(testo, "_forme", lambda: ({"ne'": "né"}, ["ne' casi previsti"]))
    assert normalizza_accenti("ne' casi previsti e ne' altri") == ("ne' casi previsti e né altri", 1)


@pytest.mark.parametrize(
    "prima,dopo,n",
    [
        ("all'articolo 7 .", "all'articolo 7.", 1),
        ("4.4 , 4.5 , 5.1", "4.4, 4.5, 5.1", 2),
        ('le parole : "di cui"', 'le parole: "di cui"', 1),
        ("(daN) : .........", "(daN): .........", 1),
        ("Aziende agricole . . . fino", "Aziende agricole . . . fino", 0),
        ('le parole ", entro il"', 'le parole ", entro il"', 0),
        ("testo senza spazi, normale.", "testo senza spazi, normale.", 0),
        ("curve pericolose, tornanti, , etc.", "curve pericolose, tornanti, , etc.", 0),
    ],
)
def test_spazi_punteggiatura(prima, dopo, n):
    from parser.testo import spazi_punteggiatura

    assert spazi_punteggiatura(prima) == (dopo, n)


def test_intestazione_di_articolo_contro_rimando():
    from parser.struttura import articolo

    assert articolo("Art. 4 - Uffici all'estero")[1:] == ("4", "Uffici all'estero")
    assert articolo("Art. 2 Definizioni 1. Agli effetti")[1] == "2"
    assert articolo("Articolo 3-bis")[1] == "3-bis"
    assert articolo("Art. 4.")[1] == "4"
    assert articolo("art. 82, comma 2, del decreto legislativo") is None
    assert articolo("Art. 5 del presente decreto si applica") is None
    assert articolo("art. 7 - disposizioni finali")[1] == "7"


def test_riga_spezzata_non_apre_partizioni():
    from parser.struttura import classifica, comma_atteso

    assert classifica("e) , dell'allegato I del D.M.")[0] == "testo"
    assert classifica("a) attuare le misure;")[:2] == ("lettera", "a")
    assert classifica("1-bis. La valutazione")[:2] == ("comma", "1-bis")
    art = {"figli": []}
    assert comma_atteso(art, "1") and not comma_atteso(art, "81")
    art["figli"] = [{"tipo": "comma", "num": "1"}]
    assert comma_atteso(art, "2") and comma_atteso(art, "1-bis") and comma_atteso(art, "5")
    art["figli"].append({"tipo": "comma", "num": "5"})
    assert not comma_atteso(art, "3")


def test_rimando_spezzato_dalla_marcatura():
    import xml.etree.ElementTree as ET

    from parser.lettori.akn import NS, LettoreAKN

    ns = NS[1:-1]
    lista = ET.fromstring(
        '<list xmlns="%s"><intro><p>di cui all\'articolo 2, comma 6, lett. </p></intro>'
        "<point><num>a)</num><content><p>e b), le funzioni sono attribuite.</p></content></point></list>" % ns
    )
    lt = LettoreAKN({"id": "x"}, fonte=object())
    intro = "di cui all'articolo 2, comma 6, lett."
    assert (
        lt._rimando_spezzato(lista, intro, set())
        == "di cui all'articolo 2, comma 6, lett. a) e b), le funzioni sono attribuite."
    )
    assert lt._rimando_spezzato(lista, "si applica quanto segue:", set()) is None
    due = ET.fromstring(
        '<list xmlns="%s"><intro><p>lett.</p></intro><point><num>a)</num><content><p>x;</p></content></point>'
        "<point><num>b)</num><content><p>y.</p></content></point></list>" % ns
    )
    assert lt._rimando_spezzato(due, "lett.", set()) is None


def test_rubrica_sostituita_nel_corpo():
    from parser.lettori.akn import LettoreAKN

    lt = LettoreAKN({"id": "x"}, fonte=object())
    art = {
        "tipo": "articolo",
        "num": "14",
        "rubrica": "Porte.",
        "figli": [
            {"tipo": "paragrafo", "num": None, "testo": "(Porte e portoni).", "figli": []},
            {"tipo": "comma", "num": "1", "etichetta": "1.", "testo": "Le porte …", "figli": []},
        ],
    }
    lt._rubriche_sostituite([art])
    assert art["rubrica"] == "(Porte e portoni)." and [c["num"] for c in art["figli"]] == ["1"]
    assert lt.b.interno["rubriche_sostituite"]["x/art-14"] == {"heading": "Porte.", "rubrica": "(Porte e portoni)."}
    assert lt.sorgente_scartata == ["Porte."]
    art2 = {
        "tipo": "articolo",
        "num": "355",
        "rubrica": "Indicazioni.",
        "figli": [
            {"tipo": "comma", "num": "1", "testo": "(Indicazioni per i recipienti).", "figli": []},
            {"tipo": "comma", "num": "2", "testo": "I recipienti …", "figli": []},
        ],
    }
    lt._rubriche_sostituite([art2])
    assert art2["rubrica"] == "(Indicazioni per i recipienti)." and [c["num"] for c in art2["figli"]] == ["1"]
    art3 = {
        "tipo": "articolo",
        "num": "2",
        "rubrica": "R",
        "figli": [{"tipo": "comma", "num": "1", "etichetta": "1.", "testo": "(Testo).", "figli": []}],
    }
    lt._rubriche_sostituite([art3])
    assert art3["rubrica"] == "R"
    art4 = {
        "tipo": "articolo",
        "num": "17",
        "rubrica": None,
        "figli": [
            {"tipo": "comma", "num": "1", "testo": "(ARTICOLO ABROGATO DAL D.L. 8 APRILE 2020, N. 23)", "figli": []}
        ],
    }
    lt._rubriche_sostituite([art4])
    assert art4["rubrica"] is None and len(art4["figli"]) == 1


def test_richiamo_di_nota_fra_doppie_parentesi():
    from parser.lettori.akn import pulisci

    assert (
        pulisci("edifici scolastici. (51) (60) ((67)) 3.3. Gli obblighi", {"51", "60", "67"})
        == "edifici scolastici. 3.3. Gli obblighi"
    )
    assert pulisci("entro ((30)) giorni", {"67"}) == "entro 30 giorni"
    assert pulisci("((1))", set()) == ""


def test_richiamo_doppio_con_nota_altrove_nell_atto():
    from parser.lettori import akn

    gettone = akn._NOTE_ATTO.set(frozenset({"4", "30"}))
    try:
        assert (
            akn.pulisci("non si applicano ai lavoratori addetti : ((4))", set())
            == "non si applicano ai lavoratori addetti :"
        )
        assert akn.pulisci("entro ((30)) giorni", set()) == "entro 30 giorni"
    finally:
        akn._NOTE_ATTO.reset(gettone)


def test_riga_fatta_solo_di_un_numero():
    from parser.lettori.akn import LettoreAKN

    lt = LettoreAKN({"id": "x"}, fonte=object())
    lt.b.apri_articolo("27", "Art. 27.", "Sottoponti")
    lt._da_righe(
        [
            "Gli impalcati devono avere un sottoponte a distanza non superiore a m.",
            "2,50.",
            "La costruzione del sottoponte può essere omessa.",
        ],
        {"eId": "art_27"},
    )
    assert [c["testo"] for c in lt.b.art["figli"]] == [
        "Gli impalcati devono avere un sottoponte a distanza non superiore a m. 2,50.",
        "La costruzione del sottoponte può essere omessa.",
    ]


def test_etichetta_di_comma_su_una_riga():
    from parser.lettori.akn import LettoreAKN

    lt = LettoreAKN({"id": "x"}, fonte=object())
    lt.b.apri_articolo("96", "Art. 96.", "Obblighi")
    lt.b.comma_("1", "1.", "I datori di lavoro:", prov={})
    lt._da_righe(
        ["a) redigono il piano operativo di sicurezza;", "2.", "L'accettazione del piano è adempimento."],
        {"eId": "art_96"},
    )
    co = [c for c in lt.b.art["figli"] if c["tipo"] == "comma"]
    assert [(c["num"], c.get("testo")) for c in co] == [
        ("1", "I datori di lavoro:"),
        ("2", "L'accettazione del piano è adempimento."),
    ]
    assert co[0]["figli"][0]["testo"] == "redigono il piano operativo di sicurezza;"


def test_commi_con_etichetta_decimale():
    from parser import struttura

    t = "Gli obblighi … obbligo giuridico. 3.1. I dirigenti scolastici x. 3.2. Gli enti y. 3.3. Gli obblighi z."
    proprio, altri = struttura.commi_decimali(t, "3")
    assert proprio == "Gli obblighi … obbligo giuridico."
    assert [(e, n, r) for e, n, r in altri] == [
        ("3.1.", "3.1", "I dirigenti scolastici x."),
        ("3.2.", "3.2", "Gli enti y."),
        ("3.3.", "3.3", "Gli obblighi z."),
    ]
    assert struttura.commi_decimali("Testo. 4.1. Altro.", "3") == ("Testo. 4.1. Altro.", [])
    assert struttura.commi_decimali("Testo. 3.2. Altro.", "3") == ("Testo. 3.2. Altro.", [])
    assert struttura.commi_decimali("Pari a 3.1 milioni.", "3")[1] == []


def test_comma_decimale_in_coda_all_ultima_lettera():
    import xml.etree.ElementTree as ET

    from parser.lettori.akn import NS, LettoreAKN

    lista = ET.fromstring(
        '<list xmlns="%s"><point><num>c)</num><content><p>cantieri oltre duecento uomini-giorno. '
        "1.1. I soggetti destinatari la trasmettono alla cassa edile.</p></content></point></list>" % NS[1:-1]
    )
    lt = LettoreAKN({"id": "x"}, fonte=object())
    lt.b.apri_articolo("99", "Art. 99.", "Notifica")
    lt.b.comma_("1", "1.", "Il committente trasmette la notifica:", prov={})
    dopo = lt._punti(lista, set(), livello=0, comma="1")
    assert dopo == [("1.1.", "1.1", "I soggetti destinatari la trasmettono alla cassa edile.")]
    assert lt.b.lettera["testo"] == "cantieri oltre duecento uomini-giorno."


def test_soppressione_resta_intera_per_d1():
    from parser import vigenza
    from parser.lettori.akn import pulisci

    t = pulisci("i soggetti beneficiari ((...)) delle iniziative ((di tirocinio)) ;", set())
    assert t == "i soggetti beneficiari ((...)) delle iniziative di tirocinio;"
    voci = vigenza.trova([{"id": "x/art-4/co-1/lett-b", "tipo": "lettera", "num": "b", "figli": [], "testo": t}])
    assert voci == [{"id": "x/art-4/co-1/lett-b", "tipo": "frammento", "campo": "testo", "frammento": "((...))"}]
    assert vigenza._togli_frammento(t, "((...))") == "i soggetti beneficiari delle iniziative di tirocinio;"
    assert vigenza._togli_frammento("orientamento ((...)) ;", "((...))") == "orientamento;"
    assert vigenza._togli_frammento("allegati XXXVIII, ((...)) , XL", "((...))") == "allegati XXXVIII, XL"
    assert vigenza._togli_frammento('Costituzione". ((...)) .', "((...))") == 'Costituzione".'
    assert vigenza._togli_frammento('trasparenza ((...))".', "((...))") == 'trasparenza".'
    assert (
        vigenza._togli_frammento("4. Altre aziende ((...)) . . . . fino a 200 addetti ((...))", "((...))")
        == "4. Altre aziende . . . . fino a 200 addetti"
    )
    voci = vigenza.trova(
        [{"id": "x/tit-5", "tipo": "titolo", "num": "5", "figli": [], "rubrica": "Ulteriori disposizioni ((...))"}]
    )
    assert voci == [{"id": "x/tit-5", "tipo": "frammento", "campo": "rubrica", "frammento": "((...))"}]


def test_allegato_akn_etichetta_e_rubrica():
    from parser.lettori.akn import LettoreAKN

    lt = LettoreAKN({"id": "x"}, fonte=object())
    tab = ("tabella", [["", "FATTISPECIE"], ["1", "Mancata elaborazione"]])
    e, r, resto = lt._rubrica_allegato(
        [
            ("riga", "ALLEGATO I"),
            ("riga", "(articolo 14, comma 1)"),
            ("riga", "Fattispecie di violazione ai fini dei provvedimenti"),
            tab,
        ]
    )
    assert (e, r, resto) == (
        "ALLEGATO I",
        "(articolo 14, comma 1) Fattispecie di violazione ai fini dei provvedimenti",
        [tab],
    )
    e, r, resto = lt._rubrica_allegato(
        [
            ("riga", "ALLEGATO II"),
            ("riga", "Casi in cui è consentito (art. 34)"),
            ("riga", "1. Aziende artigiane fino a 30 lavoratori"),
        ]
    )
    assert r == "Casi in cui è consentito (art. 34)" and resto == [
        ("riga", "1. Aziende artigiane fino a 30 lavoratori")
    ]
    e, r, resto = lt._rubrica_allegato(
        [
            ("riga", "ALLEGATO VI"),
            ("riga", "DISPOSIZIONI CONCERNENTI L'USO DELLE ATTREZZATURE"),
            ("riga", "Osservazione preliminare"),
            ("riga", "Testo."),
        ]
    )
    assert r == "DISPOSIZIONI CONCERNENTI L'USO DELLE ATTREZZATURE" and len(resto) == 2
    assert (
        lt._rubrica_allegato([("riga", "ALLEGATO XX"), ("riga", "A. Costruzione e impiego di scale portatili")])[1]
        is None
    )
    assert (
        lt._rubrica_allegato(
            [("riga", "ALLEGATO XIV"), ("riga", "Elenco delle attrezzature da sottoporre a verifica:")]
        )[1]
        is None
    )
    assert (
        lt._rubrica_allegato(
            [("riga", "ALLEGATO XIV"), ("riga", "Elenco delle attrezzature da sottoporre a"), ("riga", "verifica:")]
        )[1]
        is None
    )
    e, r, resto = lt._rubrica_allegato(
        [
            ("riga", "ALLEGATO XLIII-ter"),
            ("riga", "(articoli 244 - 261)"),
            ("riga", "(Malattia professionale correlate all'amianto"),
            ("riga", "e altro)"),
        ]
    )
    assert r == "(articoli 244 - 261)" and len(resto) == 2
    assert lt._rubrica_allegato([("riga", "ALLEGATO XLI"), ("riga", "|Atmosfera nell'ambiente di lavoro")])[1] is None
    e, r, resto = lt._rubrica_allegato(
        [
            ("riga", "ALLEGATO V"),
            ("riga", "METODI DI PRELIEVO PER LA MISURAZIONE DELLA"),
            ("riga", "CONCENTRAZIONE DI AMIANTO NELL'ARIA"),
            ("riga", "1. Testo."),
        ]
    )
    assert r == "METODI DI PRELIEVO PER LA MISURAZIONE DELLA CONCENTRAZIONE DI AMIANTO NELL'ARIA" and len(resto) == 1
    for prima, seconda in (
        ("PRESCRIZIONI DI SICUREZZA E DI SALUTE", "PER I LUOGHI DI LAVORO"),
        ("CRITERI PER IL CONTROLLO", "CLINICO DEI LAVORATORI ESPOSTI AL PIOMBO"),
    ):
        e, r, resto = lt._rubrica_allegato(
            [("riga", "ALLEGATO II"), ("riga", prima), ("riga", seconda), ("riga", "1. Testo.")]
        )
        assert r == prima + " " + seconda and len(resto) == 1
    e, r, resto = lt._rubrica_allegato(
        [
            ("riga", "ALLEGATO IX"),
            ("riga", "Valori delle tensioni nominali"),
            ("riga", "In relazione alla loro tensione i sistemi si dividono."),
        ]
    )
    assert r == "Valori delle tensioni nominali"
    e, r, resto = lt._rubrica_allegato(
        [("riga", "ALLEGATO XIV"), ("riga", "CONTENUTI MINIMI DEL CORSO"), ("riga", "PARTE TEORICA")]
    )
    assert r == "CONTENUTI MINIMI DEL CORSO"
    e, r, resto = lt._rubrica_allegato(
        [
            ("riga", "ALLEGATO IV"),
            ("riga", "ELENCO INDICATIVO DELLE ATTREZZATURE"),
            ("riga", "DISPOSITIVI DI PROTEZIONE DELLA TESTA."),
        ]
    )
    assert r == "ELENCO INDICATIVO DELLE ATTREZZATURE"
    assert (
        lt._rubrica_allegato([("riga", "ALLEGATO IV"), ("riga", "ALLEGATO ABROGATO DAL D.LGS. 9 APRILE 2008, N. 81")])[
            1
        ]
        is None
    )
    assert lt._rubrica_allegato([("riga", "Testo")])[0] is None


def test_rubrica_dal_pdf():
    from parser.lettori.pdf_allegati import rubrica_pdf

    tolte = [
        {
            "righe": [
                "ALLEGATO XXXVIII",
                "VALORI LIMITE DI ESPOSIZIONE PROFESSIONALE",
                "ALLEGATO XXXVIII29",
                "VALORI LIMITE DI ESPOSIZIONE PROFESSIONALE",
                "D.lgs. … Pagina 153 di 186",
            ],
            "richiami_in_apice": ["29"],
        }
    ]
    assert rubrica_pdf(tolte) == "VALORI LIMITE DI ESPOSIZIONE PROFESSIONALE"
    assert rubrica_pdf([{"righe": ["ALLEGATO XL", "TITOLO B7"], "richiami_in_apice": ["7"]}]) == "TITOLO B"
    assert rubrica_pdf([{"righe": ["Pagina 3 di 9"], "richiami_in_apice": []}]) is None and rubrica_pdf([]) is None


def test_note_pdf_spezzate():
    from parser.lettori.pdf_allegati import unisci_note

    el = [
        {"tipo": "tabella", "pagina": 1},
        {"tipo": "testo", "pagina": 1, "testo": "(3) La notazione indica un assorbimento si"},
        {"tipo": "testo", "pagina": 1, "testo": "attraverso la cute."},
        {"tipo": "testo", "pagina": 1, "testo": "(4) Misurato."},
    ]
    assert [x.get("testo") for x in unisci_note(el)] == [
        None,
        "(3) La notazione indica un assorbimento si attraverso la cute.",
        "(4) Misurato.",
    ]


def test_marcatori_tolti_senza_spazio_davanti_alla_punteggiatura():
    from parser.lettori.akn import pulisci

    assert pulisci("nello spazio ((cibernetico)).", set()) == "nello spazio cibernetico."
    assert pulisci("all'allegato ((XXXVIII));", set()) == "all'allegato XXXVIII;"
    assert (
        pulisci("processi lavorativi ((, anche in modalità agile))", set())
        == "processi lavorativi, anche in modalità agile"
    )
    assert (
        pulisci("il datore di lavoro , secondo le indicazioni", set()) == "il datore di lavoro , secondo le indicazioni"
    )
    assert pulisci("parola ((inserita)) dopo", set()) == "parola inserita dopo"
    assert pulisci("con le modalità previste (6).", {"6"}) == "con le modalità previste."
    assert pulisci("lettera ((a)))", set()) == "lettera a)"
    assert pulisci('servizi di telefonia))".', set()) == 'servizi di telefonia".'
    assert pulisci('le parole ((sostituite)) "a decorrere', set()) == 'le parole sostituite "a decorrere'


def test_soppressione_con_punti_spaziati():
    from parser.lettori.akn import pulisci

    assert (
        pulisci("per la previdenza sociale (INPS) (( . . . )) di dati", set())
        == "per la previdenza sociale (INPS) ((...)) di dati"
    )


def test_numeri_con_il_punto_dentro_una_lettera():
    from parser.struttura import numeri_in_linea

    t = "siano sottoposte: 1. ad interventi di controllo periodici; 2. ad interventi straordinari;"
    intro, numeri = numeri_in_linea(t, punto=True)
    assert intro == "siano sottoposte:"
    assert [(e, n) for e, n, _ in numeri] == [("1.", "1"), ("2.", "2")]
    assert numeri[1][2] == "ad interventi straordinari;"
    assert numeri_in_linea(t) == (t, [])
    assert numeri_in_linea("vedi il comma 3.1. e il 3.2.; poi", punto=True)[1] == []
    assert numeri_in_linea("al comma 1: 1.5 per cento; 2.5 per cento", punto=True)[1] == []
    assert [e for e, _, _ in numeri_in_linea("sono: 1) primo; 2) secondo", punto=True)[1]] == ["1)", "2)"]


def test_numero_unico_dentro_una_lettera():
    from parser.struttura import numeri_in_linea

    t = "preparato mutageno: 1) una sostanza o miscela corrispondente ai criteri di classificazione."
    intro, numeri = numeri_in_linea(t, punto=True)
    assert intro == "preparato mutageno:" and [(e, n) for e, n, _ in numeri] == [("1)", "1")]
    assert numeri_in_linea(t) == (t, [])
    assert numeri_in_linea("le sostanze: 2) ultime", punto=True)[1] == []
    assert numeri_in_linea("vedi la tabella 1) del regolamento", punto=True)[1] == []
