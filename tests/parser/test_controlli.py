"""Tests for `parser.controlli`, `parser.schema`, `parser.costruisci` and other modules."""

import copy

from aiuti_schema import documento

from parser import controlli
from parser.schema import itera


def test_tutti_verdi(doc_valido):
    esiti = controlli.esegui(doc_valido)
    assert all(e.ok for e in esiti), [(e.nome, e.problemi) for e in esiti]


def _arts(*nums):
    return [("articolo", n, {}, []) for n in nums]


def test_articoli_con_salto():
    e = controlli.controlla_articoli(documento(_arts("1", "2", "4")))
    assert not e.ok and "salto" in e.problemi[0]


def test_articoli_non_da_uno():
    assert not controlli.controlla_articoli(documento(_arts("2", "3"))).ok


def test_articoli_estratto_ammette_salti_ma_non_disordine():
    assert controlli.controlla_articoli(documento(_arts("4", "17", "18"), perimetro="estratto")).ok
    assert not controlli.controlla_articoli(documento(_arts("17", "4"), perimetro="estratto")).ok


def test_suffissi_in_ordine():
    assert controlli.controlla_articoli(documento(_arts("1", "1-bis", "1-ter", "2"))).ok
    assert not controlli.controlla_articoli(documento(_arts("1", "1-ter", "2"))).ok


def test_articolo_duplicato():
    e = controlli.controlla_articoli(documento(_arts("1", "2", "2", "3")))
    assert any("duplicato" in p for p in e.problemi)


def _lettere(*nums):
    return documento([("articolo", "1", {}, [("comma", "1", {}, [("lettera", n, {}, []) for n in nums])])])


def test_lettere_giuridiche():
    assert controlli.controlla_elenchi(_lettere("a", "b", "c", "c-bis", "d")).ok
    assert controlli.controlla_elenchi(_lettere("a", "b", "c", "d", "e", "f", "g", "h", "i", "l", "m")).ok


def test_lettere_j_k_come_nell_edizione_2026_art_4():
    e = controlli.controlla_elenchi(_lettere("c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "l-bis"))
    testo = " ".join(e.problemi)
    assert not e.ok
    assert "inizia da 'c'" in testo and "'j'" in testo and "'k'" in testo


def test_lettere_doppie_dopo_la_z():
    tutte = list("abcdefghilmnopqrstuvz") + ["aa", "bb", "bb-bis", "cc"]
    assert controlli.controlla_elenchi(_lettere(*tutte)).ok


def test_lettere_doppie_senza_la_z_o_miste():
    e = controlli.controlla_elenchi(_lettere("a", "b", "aa"))
    assert not e.ok and "salto" in " ".join(e.problemi)
    e = controlli.controlla_elenchi(_lettere("a", "b", "ab"))
    assert not e.ok and "'ab'" in " ".join(e.problemi)
    e = controlli.controlla_elenchi(_lettere("a", "b", "jj"))
    assert not e.ok and "'jj'" in " ".join(e.problemi)


def test_commi_consecutivi():
    d = documento([("articolo", "1", {}, [("comma", "1", {}, []), ("comma", "3", {}, [])])])
    assert not controlli.controlla_elenchi(d).ok


def test_id_rotto(doc_valido):
    d = copy.deepcopy(doc_valido)
    d["partizioni"][0]["id"] = "dpr-1955-547/tit-9"
    assert not controlli.controlla_id(d).ok


def test_sommario_contro_corpo():
    e = controlli.confronta_sommario(["1", "2", "3", "4", "5", "6", "7"], ["1", "2", "3", "4", "7"])
    assert not e.ok and e.dettagli["solo_sommario"] == ["5", "6"] and e.dettagli["solo_corpo"] == []
    assert controlli.confronta_sommario(["art. 3bis", "4"], ["3-bis", "4"]).ok


def _con_testi():
    return documento(
        [
            (
                "articolo",
                "1",
                {"etichetta": "Art. 1.", "rubrica": "Oggetto"},
                [("comma", "1", {"testo": "Le norme si applicano all'attività."}, [])],
            )
        ]
    )


def test_completezza_identica():
    sorgente = "Art. 1.\nOggetto\nLe norme si applicano all'attività."
    assert controlli.completezza(sorgente, _con_testi()).ok


def test_completezza_testo_perso():
    sorgente = "Art. 1.\nOggetto\nLe norme si applicano all'attività e ai cantieri."
    e = controlli.completezza(sorgente, _con_testi())
    assert not e.ok and "assenti dalle partizioni" in e.problemi[0]


def test_completezza_testo_in_piu_o_duplicato():
    d = _con_testi()
    d["partizioni"][0]["figli"].append(copy.deepcopy(d["partizioni"][0]["figli"][0]))
    d["partizioni"][0]["figli"][1]["num"] = "2"
    e = controlli.completezza("Art. 1.\nOggetto\nLe norme si applicano all'attività.", d)
    assert not e.ok and "assenti dalla sorgente" in e.problemi[0]


def test_completezza_usa_il_testo_fonte():
    d = _con_testi()
    comma = d["partizioni"][0]["figli"][0]
    d["_interno"] = {"testo_fonte": {comma["id"]: {"testo": "Le norme si applicano all'attivita'."}}}
    comma["testo"] = "Le norme si applicano all'attività."
    assert controlli.completezza("Art. 1. Oggetto Le norme si applicano all'attivita'.", d).ok


def test_itera_copre_allegati(doc_valido):
    assert any(n["tipo"] == "tabella" for n, _, _ in itera(doc_valido))


def test_commi_decimali_in_ordine():
    assert controlli.sequenza("comma", ["1", "2", "3", "3.1", "3.2", "3.3", "3-bis", "4"]) == []
    assert controlli.sequenza("comma", ["1", "2", "3", "3.1", "3.2", "3.3", "4"]) == []
    assert controlli.sequenza("comma", ["10", "10-bis", "10-ter", "10-ter.1", "10-quater"], completa=False) == []
    assert controlli.sequenza("comma", ["1", "1.1", "1.1.1", "1.2", "2"]) == []


def test_commi_decimali_fuori_ordine():
    assert controlli.sequenza("comma", ["1", "2", "3", "3.2"])
    assert controlli.sequenza("comma", ["1", "2", "3", "3.1", "3.1"])
    assert controlli.sequenza("comma", ["1", "2", "3", "3-bis", "3.1"])
    assert controlli.sequenza("comma", ["1", "2", "3", "4.1"])
    assert controlli.sequenza("comma", ["1", "2", "3", "3.1", "3-ter"])


def test_controlli_della_build_sul_documento_pubblicato():
    import copy

    from aiuti_schema import documento

    from parser.costruisci import esegui_controlli
    from parser.struttura import per_completezza

    doc = documento(
        [
            (
                "articolo",
                "1",
                {},
                [
                    (
                        "comma",
                        "1",
                        {"testo": "Si intende per:"},
                        [("lettera", "a", {"testo": "prima;"}, []), ("lettera", "j", {"testo": "seconda."}, [])],
                    )
                ],
            )
        ]
    )
    art = doc["partizioni"][0]
    segnaposto = {
        "id": art["id"],
        "tipo": "articolo",
        "num": "1",
        "figli": [],
        "testo": "ARTICOLO ABROGATO DAL D.LGS. 9 APRILE 2008, N. 81",
        "vigenza": dict(art["vigenza"]),
    }
    doc["_interno"] = {
        "sostituzioni": [{"id": art["id"], "tipo": "partizione", "originale": copy.deepcopy(segnaposto)}]
    }

    def rossi(esiti):
        return [p for e in esiti if not e.ok for p in e.problemi]

    assert any("'j'" in p for p in rossi(esegui_controlli(doc)))
    from parser import controlli

    assert not any("'j'" in p for p in rossi(controlli.esegui(per_completezza(doc))))


def test_costruisci_usa_esegui_controlli():
    import inspect

    from parser import costruisci

    sorgente = inspect.getsource(costruisci.costruisci)
    assert "esegui_controlli(doc, fonti_grezze)" in sorgente
    assert "controlli.esegui(per_completezza" not in sorgente


def test_completezza_grezza_solo_con_le_fonti():
    from aiuti_schema import documento

    from parser.costruisci import esegui_controlli

    doc = documento([("articolo", "1", {}, [("comma", "1", {"testo": "Testo."}, [])])])
    assert not any(e.nome == "completezza contro la fonte grezza" for e in esegui_controlli(doc))


def test_fonti_completezza_dalla_configurazione(monkeypatch):
    from parser.config import carica, percorso
    from parser.costruisci import fonti_completezza

    monkeypatch.setitem(carica()["percorsi"], "akn_cache", "/tmp/cache_di_prova")
    f = fonti_completezza(pdf_gu=["/tmp/pdf_letto"])
    assert f["akn_cache"] == ["/tmp/cache_di_prova"]
    assert f["pdf_gu"] == ["/tmp/pdf_letto", str(percorso("gazzetta_pdf")), str(percorso("fonti_aggiunte"))]


def test_completezza_grezza_non_eseguita_e_rossa():
    from aiuti_schema import documento

    from parser.costruisci import COMPLETEZZA_GREZZA, completezza_grezza

    doc = documento([("articolo", "1", {}, [("comma", "1", {"testo": "Testo."}, [])])])
    doc["_interno"] = {}
    doc["perimetro"] = {"tipo": "estratto"}
    e = completezza_grezza(doc, {})
    assert e.nome == COMPLETEZZA_GREZZA and not e.ok and "perimetro estratto" in e.problemi[0]
    doc["perimetro"] = {"tipo": "completo"}
    e = completezza_grezza(doc, {"akn_cache": ["/non/esiste"]})
    assert (
        not e.ok
        and e.problemi[0].startswith(
            ("non eseguito: KeyError", "non eseguito: ValueError", "non eseguito: FileNotFoundError")
        )
        and "traccia" in e.dettagli
    )


def test_completezza_grezza_rossa_con_il_riassunto(monkeypatch):
    from aiuti_schema import documento

    from parser import completezza_grezza as cg
    from parser.costruisci import completezza_grezza

    doc = documento([("articolo", "1", {}, [("comma", "1", {"testo": "Testo."}, [])])])
    doc["_interno"] = {}
    doc["perimetro"] = {"tipo": "completo"}
    conti = {"corpo": 10, "uscita": 6, "apparato": 0, "scartato": 0, "spostato": 0, "persi": 4}
    v11 = {
        "corpo_principale": 10,
        "corpo_altre_fonti": 5,
        "altre_fonti_file": 1,
        "altre_fonti_confronti": 2,
        "scartato_per_motivo": {},
        "voci_senza_riscontro": [],
        "voci_senza_riscontro_per_tipo": {},
        "uscita_in_piu": 0,
    }
    es = dict(
        conti,
        grezzo="/x/fonte.xml",
        perdite_per_zona={"body": 4},
        **v11,
        perdite=[{"zona": "body", "posizione": "Body, art_1", "estratto": "Test", "lunghezza": 4}],
    )
    forma = {"F1": [], "F2": [{"id": "x"}], "F3": [], "F4": []}
    conteggi = {"F1": 0, "F2": 1, "F3": 0, "F4": 0, "F3_allegati": 0, "F1_non_spiegati": 0}
    monkeypatch.setattr(
        cg,
        "cancello",
        lambda *a, **k: {
            "ok": False,
            "bloccanti": [{"tipo": "persi", "caratteri": 4}],
            "persi": 4,
            "avvisi": [],
            "completezza": es,
            "forma": forma,
            "forma_conteggi": conteggi,
        },
    )
    e = completezza_grezza(doc, {})
    assert not e.ok and e.dettagli["persi"] == 4 and e.dettagli["grezzo"] == "fonte.xml"
    assert e.dettagli["riassunto"].startswith("4 caratteri persi in 1 tratti; corpo 10 = uscita 6")
    assert e.dettagli["riassunto"].endswith("fonte.xml + 5 caratteri da 1 altri file (2 confronti)")
    assert e.dettagli["corpo_altre_fonti"] == 5 and e.dettagli["voci_senza_riscontro"] == 0
    assert e.dettagli["voci_senza_riscontro_per_tipo"] == {}
    assert e.problemi == ["Body, art_1: «Test» (4 caratteri)"]
    assert e.dettagli["forma"] == conteggi
    es0 = dict(es, persi=0, perdite=[], perdite_per_zona={})
    monkeypatch.setattr(
        cg,
        "cancello",
        lambda *a, **k: {
            "ok": False,
            "bloccanti": [{"tipo": "motivo_fuori_elenco", "motivo": "m"}],
            "persi": 0,
            "avvisi": [],
            "completezza": es0,
            "forma": forma,
            "forma_conteggi": conteggi,
        },
    )
    e = completezza_grezza(doc, {})
    assert not e.ok and e.problemi[-1].startswith("bloccante:") and "bloccanti:" in e.dettagli["riassunto"]
