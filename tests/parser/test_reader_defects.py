"""Tests for `parser.vigenza`, `parser.lettori.akn`."""

from parser import vigenza as V


def _lettore():
    from parser.lettori.akn import LettoreAKN

    lt = LettoreAKN({"id": "x"}, fonte=object())
    lt.b.apri_articolo("2", "Art. 2.", "Gli obiettivi")
    return lt


def test_periodo_senza_etichetta_dopo_un_elenco_numerato_apre_il_comma_delle_lettere():
    lt = _lettore()
    lt._da_righe(
        [
            "Il conseguimento delle finalita' e' assicurato mediante:",
            "1) la formazione di una moderna coscienza sanitaria;",
            "8) la formazione professionale e permanente del personale.",
            "Il servizio sanitario nazionale nell'ambito delle sue competenze persegue:",
            "a) il superamento degli squilibri territoriali;",
            "b) la sicurezza del lavoro.",
        ],
        {"eId": "art_2"},
    )
    co = lt.b.art["figli"]
    assert [c["tipo"] for c in co] == ["comma", "comma"]
    assert [(f["tipo"], f["num"]) for f in co[0]["figli"]] == [("numero", "1"), ("numero", "8")]
    assert co[1]["testo"].startswith("Il servizio sanitario nazionale")
    assert [(f["tipo"], f["num"]) for f in co[1]["figli"]] == [("lettera", "a"), ("lettera", "b")]
    assert co[0]["figli"][1]["figli"] == []


def test_lettere_dentro_una_voce_numerata_restano_paragrafi_della_voce():
    lt = _lettore()
    lt.b.comma_("1", "1.", "Ai fini del presente decreto si intende per:", prov={})
    lt._da_righe(["149) sorgente:", "a) una sorgente sigillata;", "b) una sorgente non sigillata."], {"eId": "art_7"})
    voce = lt.b.art["figli"][0]["figli"][0]
    assert voce["tipo"] == "numero" and [f["tipo"] for f in voce["figli"]] == ["paragrafo", "paragrafo"]


def test_provenienza_del_paragrafo_d_allegato_e_quella_dell_allegato():
    prov = {"x/all-g": {"nome": "Allegato G"}}
    assert V._nodo_con_provenienza(prov, "x/all-g/par-2") == "x/all-g"
    assert V._nodo_con_provenienza(prov, "x/all-g/lett-a/par-1") == "x/all-g"
    prov["x/all-g/par-2"] = {"eId": "p2"}
    assert V._nodo_con_provenienza(prov, "x/all-g/par-2") == "x/all-g/par-2"


def test_nessuna_risalita_fuori_dall_allegato_ne_a_un_antenato_intermedio():
    prov = {"x/all-1/art-5": {"nome": "CODICE CIVILE-art. 5"}, "x/art-3": {"eId": "art_3"}}
    assert V._nodo_con_provenienza(prov, "x/all-1/art-5/par-4") == "x/all-1/art-5/par-4"
    assert V._nodo_con_provenienza(prov, "x/art-3/co-1") == "x/art-3/co-1"
    assert V._nodo_con_provenienza({}, "x/all-g/par-2") == "x/all-g/par-2"


def test_d15_provenienza_si_ferma_al_primo_antenato_che_ce_l_ha():
    prov = {"x/all-1": {"nome": "Allegato 1"}, "x/all-1/art-5": {"eId": "art_5"}}
    assert V._nodo_con_provenienza(prov, "x/all-1/art-5/par-4") == "x/all-1/art-5"
    assert V._nodo_con_provenienza(prov, "x/all-1/art-5/par-4/let-a") == "x/all-1/art-5"
    assert V._nodo_con_provenienza(prov, "x/all-1/art-6/par-1") == "x/all-1"
    assert (
        V._nodo_con_provenienza(
            {"x/all-1": {"nome": "A"}, "x/all-1/art-2/co-1": {"eId": "c"}}, "x/all-1/art-2/co-1/let-a"
        )
        == "x/all-1/art-2/co-1"
    )
    assert V._nodo_con_provenienza({"x/all-2": {"nome": "B"}}, "x/all-1/art-5/par-4") == "x/all-1/art-5/par-4"
    assert V._nodo_con_provenienza(prov, "x/all-1/art-5/par-4", "attachment_articolo") == "x/all-1/art-5"


def _allegato(*testi, tipo="allegato"):
    return {
        "id": "x/all-a",
        "tipo": tipo,
        "figli": [
            {"id": "x/all-a/par-%d" % (i + 1), "tipo": "paragrafo", "testo": t, "figli": []}
            for i, t in enumerate(testi)
        ],
    }


def test_segnaposto_dell_allegato_spezzato_su_due_righe():
    a = _allegato(
        "Allegato A PROVVEDIMENTO ABROGATO DAL D.L. 22 DICEMBRE 2008, N. 200,",
        "CONVERTITO CON MODIFICAZIONI DALLA L. 18 FEBBRAIO 2009, N. 9",
    )
    assert V.intero(a)
    assert V.trova([a]) == [{"id": "x/all-a", "tipo": "partizione"}]


def test_segnaposto_spezzato_non_vale_con_testo_vero_ne_fuori_dagli_allegati():
    a = _allegato("ALLEGATO ABROGATO DAL D.LGS. 2 NOVEMBRE 2021, N. 179,", "Restano ferme le disposizioni transitorie.")
    assert not V.intero(a)
    assert not V.intero(_allegato("Elenco dei rifiuti", "CODICE CER"))
    art = _allegato(
        "ARTICOLO ABROGATO DAL D.L. 22 DICEMBRE 2008, N. 200,",
        "CONVERTITO CON MODIFICAZIONI DALLA L. 9/2009",
        tipo="articolo",
    )
    assert not V.intero(art)
    b = _allegato("ALLEGATO ABROGATO DAL D.L. 22 DICEMBRE 2008, N. 200,", "CONVERTITO CON MODIFICAZIONI")
    b["figli"][1]["tipo"] = "lettera"
    assert not V.intero(b)


def test_segnaposto_gia_chiuso_seguito_da_paragrafi_maiuscoli_non_e_intero():
    a = _allegato("((ALLEGATO ABROGATO DAL D.LGS. 152/2006))", "CER 01 01 01", "CER 01 01 02")
    assert not V.intero(a)
    assert {"id": "x/all-a", "tipo": "partizione"} not in V.trova([a])
    assert not V.intero(
        _allegato("((ALLEGATO ABROGATO DAL D.LGS. 3 APRILE 2006, N. 152))", "TABELLA A", "ELENCO DEI RIFIUTI")
    )
    assert not V.intero(_allegato("ALLEGATO ABROGATO DAL D.LGS. 3 APRILE 2006, N. 152.", "CONVERTITO 1 2 3"))
    assert not V.intero(_allegato("ALLEGATO ABROGATO DAL D.L. 22 DICEMBRE 2008, N. 200,", "TABELLA B"))
    assert not V.intero(
        _allegato("((ALLEGATO ABROGATO DAL D.L. 22 DICEMBRE 2008, N. 200,", "CONVERTITO CON MODIFICAZIONI", "1. PIOMBO")
    )
    assert not V.intero(
        _allegato("TABELLA A SOPPRESSA DAL D.L. 22 DICEMBRE 2008, N. 200.", "TABELLA B", "1. PIOMBO 2. MERCURIO")
    )
    assert not V.intero(_allegato("NUMERO 3 SOPPRESSO DALLA L. 6 AGOSTO 2008, N. 133.", "4. 1.000", "5. 2.000"))


def test_segnaposto_spezzato_vero_con_le_parentesi_resta_intero():
    a = _allegato(
        "Allegato A ((PROVVEDIMENTO ABROGATO DAL D.L. 22 DICEMBRE 2008, N. 200,",
        "CONVERTITO CON MODIFICAZIONI DALLA L. 18 FEBBRAIO 2009, N. 9))",
    )
    assert V.intero(a)
    assert V.trova([a]) == [{"id": "x/all-a", "tipo": "partizione"}]
