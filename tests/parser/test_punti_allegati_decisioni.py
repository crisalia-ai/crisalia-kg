"""Tests for `parser.punti_allegati`, `parser.struttura`, `parser.controlli`."""


def test_etichetta_mostrata_da_word():
    from parser.punti_allegati import _tutte, piano

    r, an, _ = piano(
        [
            ("paragrafo", "1. Soggetti", None),
            ("paragrafo", "le Regioni;", "a)"),
            ("paragrafo", "INPS;", "b)"),
            ("paragrafo", "c) le scuole edili.", None),
            ("paragrafo", "Testo libero.", "•"),
        ]
    )
    us = [(u.tipo, u.chiave, u.etichetta, u.testo) for u in _tutte(r)]
    assert ("lettera", "pt-1/lett-a", None, "le Regioni;") in us
    assert ("lettera", "pt-1/lett-c", "c)", "le scuole edili.") in us
    assert not any(a["tipo"] == "salto" for a in an)
    lett_c = [u for u in _tutte(r) if u.chiave == "pt-1/lett-c"][0]
    assert lett_c.figli == [4]


def test_migliaia_non_sono_punti():
    from parser.punti_allegati import _tutte, piano

    r, an, _ = piano(
        [("paragrafo", "1. Valori"), ("paragrafo", "1.500 kg di carico massimo."), ("paragrafo", "1.2 Altro.")]
    )
    assert [u.chiave for u in _tutte(r)] == ["pt-1", "pt-1-2"]


def test_voci_incollate_negli_allegati_e_voci_vuote():
    from parser.struttura import Costruttore

    b = Costruttore("x")
    b.apri_allegato("A", "Allegato A", None)
    for t in [
        "1. Corsi",
        "a) indicare il responsabile; b) indicare i docenti;",
        "c) tenuta del registro; d)",
        "e) numero; f) g) assenze. h)",
    ]:
        b.paragrafo(t)
    doc = b.documento(
        {"tipo": "dlgs", "numero": 1, "anno": 2000, "data": None, "titolo": "t"}, {}, {"tipo": "completo"}
    )
    pt = doc["allegati"][0]["figli"][0]
    assert [(n["num"], n["testo"]) for n in pt["figli"]] == [
        ("a", "indicare il responsabile;"),
        ("b", "indicare i docenti;"),
        ("c", "tenuta del registro; d)"),
        ("e", "numero; f) g) assenze. h)"),
    ]
    assert [v["nuova"] for v in doc["_interno"]["voci_separate"]] == ["x/all-a/pt-1/lett-b"]


def test_sequenze_negli_allegati_a_punti_sono_avvisi():
    from parser import controlli
    from parser.struttura import Costruttore

    b = Costruttore("x")
    b.apri_allegato("A", "Allegato A", None)
    for t in ["12. Modifiche", "12.9 La lettera h) è così sostituita:", "h) gli organismi paritetici;"]:
        b.paragrafo(t)
    doc = b.documento(
        {"tipo": "dlgs", "numero": 1, "anno": 2000, "data": None, "titolo": "t"}, {}, {"tipo": "completo"}
    )
    assert controlli.controlla_elenchi(doc).ok
    assert any(s["viene"] == "h" for s in doc["_interno"]["punti_allegati"]["salti"])


def test_punto_mostrato_da_word():
    from parser.punti_allegati import _tutte, piano

    r, an, _ = piano(
        [
            ("paragrafo", "12. Modifiche", None),
            ("paragrafo", "12.9 Prima.", None),
            ("paragrafo", "Seconda modifica", "12.10"),
            ("paragrafo", "ENTRATA IN VIGORE", "13."),
            ("paragrafo", "consistenza numerica", "1."),
            ("paragrafo", "ampiezza", "2."),
        ]
    )
    assert [u.chiave for u in _tutte(r)] == ["pt-12", "pt-12-9", "pt-12-10"]
