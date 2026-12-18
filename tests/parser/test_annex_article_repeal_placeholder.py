"""Tests for `parser.vigenza`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from parser import vigenza as V

SEG = "((PROVVEDIMENTO ABROGATO DAL D.P.R. 13 DICEMBRE 2010, N. 248))"
VIG = {"stato": "vigente", "data_testo": None, "abrogato_da": None}


def test_il_nome_si_confronta_sui_soli_alfanumerici_senza_accenti():
    nome = "Disciplina dell'attività è-art. 2"
    riga = "DISCIPLINA DELL ATTIVITA E' - ART. 2 " + SEG
    assert V.segnaposto_solo_articolo_annesso([riga], nome, "2") is not None


def test_la_punteggiatura_che_chiude_il_nome_si_consuma_nel_testo():
    nome = "Regolamento-art. 31(I)"
    assert V.segnaposto_solo_articolo_annesso(["Regolamento-art. 31 (I) " + SEG], nome, "31(I)") is not None
    assert V.fine_intestazione_annesso("Regolamento-art. 31(I)", "Regolamento-art. 31(I) " + SEG, "31(I)") == len(
        "Regolamento-art. 31(I) "
    )


def test_art_n_con_le_parti_del_numero_separate_da_spazio_trattino_o_niente():
    for riga in ("Art. 67 bis " + SEG, "ART. 67-BIS. " + SEG, "Articolo 67bis " + SEG):
        assert V.segnaposto_solo_articolo_annesso([riga], "Altro testo-art. 67 bis", "67 bis") is not None, riga
    assert V.segnaposto_solo_articolo_annesso(["Art. 68 bis " + SEG], "Altro testo-art. 67 bis", "67 bis") is None


def test_senza_intestazione_riconoscibile_il_testo_davanti_al_segnaposto_e_testo():
    assert V.segnaposto_solo_articolo_annesso(["Premessa varia. " + SEG], "Regolamento-art. 3", "3") is None


def test_una_parentesi_semplice_dentro_il_blocco_e_ammessa_due_livelli_no():
    nome = "Tariffa-art. 4"
    uno = "((ARTICOLO ABROGATO DAL D.M. 5 MAGGIO 1999 (G.U. N. 120)))"
    assert V.segnaposto_solo_articolo_annesso([nome, uno], nome, "4") is not None
    due = "((ARTICOLO ABROGATO DAL D.M. (5 (bis)) 1999))"
    assert V.segnaposto_solo_articolo_annesso([nome, due], nome, "4") is None


def test_ha_confermato_l_abrogazione_e_un_segnaposto():
    nome = "Tariffa-art. 5"
    conf = "((IL D.LGS. 8 NOVEMBRE 2021, N. 207 HA CONFERMATO L'ABROGAZIONE DEL PRESENTE ARTICOLO))"
    assert V.solo_segnaposto(conf)
    assert V.segnaposto_solo_articolo_annesso([nome, conf], nome, "5") is not None


def test_solo_le_maiuscole_valgono_e_un_blocco_senza_abrogazione_e_testo():
    assert not V.solo_segnaposto("((articolo abrogato dal d.p.r. 1/2000))")
    assert not V.solo_segnaposto("((ARTICOLO MODIFICATO DAL D.P.R. 1/2000))")
    assert not V.solo_segnaposto("")
    assert V.solo_segnaposto(SEG + " ; " + SEG + ".")
    assert not V.solo_segnaposto(SEG + " Testo vero.")


def test_abrogante_a_numero_romano_non_e_riconoscibile():
    nome = "Codice-art. 9"
    rom = "((ARTICOLO ABROGATO DAL REGIO DECRETO 20 LUGLIO 1896, N. CCLXII (262)))"
    x = V.segnaposto_solo_articolo_annesso([nome, rom], nome, "9")
    assert x is not None and x["abrogato_da"] is None and x["serie_romana"] is True and x["come_modificato"] is False
    ar = V.segnaposto_solo_articolo_annesso(
        [nome, "((ARTICOLO ABROGATO DAL REGIO DECRETO 20 LUGLIO 1896, N. 262))"], nome, "9"
    )
    assert ar["serie_romana"] is False and ar["abrogato_da"] == "rd-1896-262"


def test_come_modificato_e_un_segnale_del_segnaposto():
    nome = "Codice-art. 10"
    cm = "((ARTICOLO ABROGATO DAL D.LGS. 1 GIUGNO 2011, N. 99, COME MODIFICATO DAL D.LGS. 3 MARZO 2012, N. 7))"
    x = V.segnaposto_solo_articolo_annesso([nome, cm], nome, "10")
    assert x["come_modificato"] is True and x["serie_romana"] is False
    assert V.segnali_segnaposto(SEG) == {"come_modificato": False, "serie_romana": False}
    assert V.segnali_segnaposto("come modificato dal")["come_modificato"] is False


ATTO = "dlgs-1990-1"
CONT = ATTO + "/all-1"


def _art(num, vig=None):
    aid = "%s/art-%s" % (CONT, num)
    return {
        "id": aid,
        "tipo": "articolo",
        "num": num,
        "vigenza": vig or dict(VIG),
        "figli": [{"id": aid + "/par-1", "tipo": "paragrafo", "num": "1", "testo": "Testo", "figli": []}],
    }


def _doc(articoli, sorgente):
    cont = {"id": CONT, "tipo": "allegato", "num": "1", "figli": articoli, "vigenza": dict(VIG)}
    return {
        "id": ATTO,
        "partizioni": [],
        "allegati": [cont],
        "_interno": {"dubbi": [], "annessi_solo_segnaposto": sorgente, "provenienza": {}},
    }


def test_la_traccia_porta_i_segnali_solo_quando_sono_veri_e_il_romano_toglie_l_abrogante():
    a, b, c = _art("1"), _art("2"), _art("3")
    d = _doc(
        [a, b, c],
        {
            a["id"]: {"abrogato_da": None, "residuo": SEG, "come_modificato": False, "serie_romana": True},
            b["id"]: {"abrogato_da": "dpr-2010-248", "residuo": SEG, "come_modificato": True, "serie_romana": False},
            c["id"]: {"abrogato_da": "dpr-2010-248", "residuo": SEG, "come_modificato": False, "serie_romana": False},
        },
    )
    V.articoli_annesso_solo_segnaposto(d)
    t = d["_interno"]["articoli_annesso_abrogati"]
    assert (
        t[a["id"]]["serie_romana"] is True and t[a["id"]]["abrogato_da"] is None and a["vigenza"]["abrogato_da"] is None
    )
    assert (
        t[b["id"]]["come_modificato"] is True
        and "serie_romana" not in t[b["id"]]
        and b["vigenza"]["abrogato_da"] == "dpr-2010-248"
    )
    assert set(t[c["id"]]) == {"abrogato_da", "data_abrogazione", "origine", "vigenza_prima"}


def test_un_articolo_gia_abrogato_da_d1_con_abrogante_romano_perde_l_abrogante_sbagliato():
    ab = {"stato": "abrogato", "data_testo": None, "abrogato_da": "rd-1896-262", "data_abrogazione": "1900-01-01"}
    a = _art("1", vig=dict(ab))
    d = _doc([a], {a["id"]: {"abrogato_da": None, "residuo": SEG, "come_modificato": False, "serie_romana": True}})
    V.articoli_annesso_solo_segnaposto(d)
    assert a["vigenza"]["abrogato_da"] is None and a["vigenza"]["data_abrogazione"] == "1900-01-01"
    t = d["_interno"]["articoli_annesso_abrogati"][a["id"]]
    assert t["origine"] == "segnaposto_nell_articolo" and t["serie_romana"] is True and t["abrogato_da"] is None


def test_la_regola_vale_per_qualunque_atto_senza_ids_nel_codice():
    aid = "legge-1950-7/all-3/art-8"
    a = {
        "id": aid,
        "tipo": "articolo",
        "num": "8",
        "vigenza": dict(VIG),
        "figli": [{"id": aid + "/par-1", "tipo": "paragrafo", "num": "1", "testo": "t", "figli": []}],
    }
    d = {
        "id": "legge-1950-7",
        "partizioni": [],
        "allegati": [{"id": "legge-1950-7/all-3", "tipo": "allegato", "num": "3", "figli": [a]}],
        "_interno": {
            "annessi_solo_segnaposto": {aid: {"abrogato_da": "dpr-2010-248", "residuo": SEG}},
            "provenienza": {},
        },
    }
    V.articoli_annesso_solo_segnaposto(d)
    assert a["vigenza"]["stato"] == "abrogato" and a["vigenza"]["abrogato_da"] == "dpr-2010-248"


def test_l_abrogante_e_il_primo_atto_nominato_non_la_legge_di_conversione():
    nome = "Codice-art. 11"
    seg = (
        "((ARTICOLO ABROGATO DAL DECRETO-LEGGE 25 GIUGNO 2008, N. 112, CONVERTITO, CON MODIFICAZIONI, DALLA LEGGE "
        "6 AGOSTO 2008, N. 133))"
    )
    x = V.segnaposto_solo_articolo_annesso([nome, seg], nome, "11")
    assert x["abrogato_da"] == "dl-2008-112"
    frammento, romana = V.primo_abrogante(seg)
    assert frammento.upper().endswith("N. 112") and romana is False
    seg2 = "((ARTICOLO ABROGATO DALLA LEGGE 3 MARZO 1950, N. 7, E DAL R.D. 20 LUGLIO 1896, N. CCLXII (262)))"
    y = V.segnaposto_solo_articolo_annesso([nome, seg2], nome, "11")
    assert y["serie_romana"] is False and y["abrogato_da"] == "legge-1950-7"


def test_l_abrogante_della_data_e_quello_del_segnaposto_anche_se_d1_aveva_gia_abrogato_con_un_altro():
    ab = {"stato": "abrogato", "data_testo": None, "abrogato_da": "legge-2008-133", "data_abrogazione": "2008-06-25"}
    a, b = _art("1", vig=dict(ab)), _art("2")
    d = _doc(
        [a, b],
        {
            a["id"]: {"abrogato_da": "dl-2008-112", "residuo": SEG, "come_modificato": False, "serie_romana": False},
            b["id"]: {"abrogato_da": None, "residuo": SEG, "come_modificato": False, "serie_romana": True},
        },
    )
    V.articoli_annesso_solo_segnaposto(d)
    assert d["_interno"]["articoli_annesso_abrogati"][a["id"]]["abrogato_da"] == "legge-2008-133"
    sg = d["_interno"]["annessi_segnali"]
    assert (
        sg[a["id"]]["abrogato_da"] == "dl-2008-112"
        and sg[b["id"]]["abrogato_da"] is None
        and sg[b["id"]]["serie_romana"] is True
    )
