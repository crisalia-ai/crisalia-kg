"""Tests for `ricerca_normattiva.grafo_esporta`, `ricerca_normattiva.time_config`."""

import argparse
import collections
import copy
import csv
import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ricerca_normattiva import grafo_esporta as GE
from ricerca_normattiva import time_config as TW

CFG = TW.carica()
COL = ["codice", "tipo", "anno", "denominazione", "data_atto", "numero"]
A = "legge-2000-1"


def iv(dal, al, stato="vigente", testo="testo", flag=(), fine=None, rubrica=None, n=None):
    return {
        "dal": dal,
        "al": al,
        "stato": stato,
        "flag": list(flag),
        "impronta": "i" + str(dal),
        "testo": [rubrica, testo, None],
        "vigenza_parser": None,
        "versioni": [0],
        **({"flag_fine": fine} if fine else {}),
    }


def part(pid, ivs, padre=A, tipo="articolo"):
    return {"tipo": tipo, "num": "1", "etichetta": "Art. 1", "padre": padre, "intervalli": ivs}


def storico(atto=A, parts=None, vig=None, ricav=None, eventi=None, novelle=None, mod=None, codice="000U0001"):
    return {
        "atto": atto,
        "codice": codice,
        "versioni": [{"V": 0}],
        "verde": True,
        "osservato_fino_al": "2026-10-31",
        "vigenza_atto": vig or {"stato": "vigente"},
        "vigenza_ricavata": ricav,
        "partizioni": parts or {},
        "eventi": eventi or [],
        "novelle": novelle or [],
        "modifiche_attive": mod or [],
        "citazioni": [],
    }


def corregge(s, data_eff=None, cfg=CFG):
    n = collections.Counter()
    TW.correggi_partizioni(s, data_eff, cfg, n)
    return n


def test_z1_durata_zero_vera_prende_lo_stato():
    p = A + "/art-1"
    s = storico(
        parts={
            p: part(
                p,
                [iv("2005-01-01", "2005-01-01", flag=["solo_in_versione_sostituita_stesso_giorno"], fine=["sparita"])],
            )
        }
    )
    n = corregge(s)
    x = s["partizioni"][p]["intervalli"][0]
    assert x["stato"] == "sostituito_stesso_giorno" and "solo_in_versione_sostituita_stesso_giorno" in x["flag"]
    assert (x["dal"], x["al"]) == ("2005-01-01", "2005-01-01")
    assert n["Z1_sostituito_stesso_giorno_corpo"] == 1


def test_z1_un_giorno_vero_non_si_tocca():
    p = A + "/art-1"
    s = storico(parts={p: part(p, [iv("2005-01-01", "2005-01-01"), iv("2005-01-02", None, testo="altro")])})
    n = corregge(s)
    assert [x["stato"] for x in s["partizioni"][p]["intervalli"]] == ["vigente", "vigente"]
    assert n["Z2_un_giorno_vero_corpo"] == 1 and n["Z1_sostituito_stesso_giorno_corpo"] == 0


def test_z1_modi_della_configurazione():
    p = A + "/art-1"
    base = lambda: storico(
        parts={
            p: part(
                p,
                [
                    iv("2004-01-01", "2004-12-31"),
                    iv("2005-01-01", "2005-01-01", flag=["solo_in_versione_sostituita_stesso_giorno"]),
                ],
            )
        }
    )
    s = base()
    corregge(s, cfg=dict(CFG, zero_vera={"modo": "invariato", "stato": "x"}))
    assert s["partizioni"][p]["intervalli"][1]["stato"] == "vigente"
    s = base()
    n = corregge(s, cfg=dict(CFG, zero_vera={"modo": "togli", "stato": "x"}))
    assert [x["dal"] for x in s["partizioni"][p]["intervalli"]] == ["2004-01-01"] and n["Z1_tolti_corpo"] == 1
    s = storico(
        parts={p: part(p, [iv("2005-01-01", "2005-01-01", flag=["solo_in_versione_sostituita_stesso_giorno"])])}
    )
    corregge(s, cfg=dict(CFG, zero_vera={"modo": "togli", "stato": "sostituito_stesso_giorno"}))
    assert [x["stato"] for x in s["partizioni"][p]["intervalli"]] == ["sostituito_stesso_giorno"]


def test_configurazione_senza_chiavi_o_con_valori_non_ammessi(tmp_path):
    import yaml

    c = yaml.safe_load(open(TW.percorso(), encoding="utf-8"))
    del c["date_prima_dell_abrogante"]["soglia_giorni"]
    f = tmp_path / "c.yaml"
    f.write_text(yaml.safe_dump(c), encoding="utf-8")
    with pytest.raises(KeyError):
        TW.carica(str(f))
    c = yaml.safe_load(open(TW.percorso(), encoding="utf-8"))
    c["novelle_tipo_posizione"]["modo"] = "ricavato"
    f.write_text(yaml.safe_dump(c), encoding="utf-8")
    with pytest.raises(ValueError):
        TW.carica(str(f))


def test_motivo_della_fine():
    p, q, r = A + "/art-1", A + "/art-2", A + "/art-3"
    s = storico(
        parts={
            p: part(p, [iv("2001-01-01", "2001-12-31"), iv("2002-01-01", None, testo="b")]),
            q: part(q, [iv("2001-01-01", "2001-12-31", fine=["sparita"]), iv("2003-01-01", None, flag=["inserito"])]),
            r: part(r, [iv("2001-01-01", "2001-01-01", fine=["sparita"])]),
        }
    )
    n = corregge(s)
    mf = {k: [x["motivo_fine"] for x in P["intervalli"]] for k, P in s["partizioni"].items()}
    assert mf == {p: ["", ""], q: ["fine_sparita", ""], r: ["fine_sparita"]}
    assert n["C5b_chiuso_senza_successore_contiguo_fine_sparita_corpo"] == 2


def test_motivo_della_fine_prima_di_un_non_letto_e_non_dichiarata():
    p, q = A + "/art-1", A + "/art-2"
    s = storico(
        parts={
            p: part(
                p,
                [
                    iv("2001-01-01", "2001-12-31"),
                    iv("2003-01-01", "2003-12-31", stato="non_letto"),
                    iv("2004-01-01", None, flag=["dopo_non_letto"]),
                ],
            ),
            q: part(q, [iv("2001-01-01", "2001-12-31")]),
        }
    )
    n = corregge(s)
    assert s["partizioni"][p]["intervalli"][0]["motivo_fine"] == "seguito_da_non_letto"
    assert s["partizioni"][q]["intervalli"][0]["motivo_fine"] == "fine_non_dichiarata"
    assert n["C5b_chiuso_senza_successore_contiguo_fine_non_dichiarata_corpo"] == 1


def test_t2_conferma_dell_abrogazione_nel_corpo_passa_ad_abrogato():
    p = A + "/art-1"
    s = storico(
        parts={
            p: part(
                p,
                [
                    iv("2001-01-01", "2001-12-31", testo="vero"),
                    iv("2002-01-01", "2002-12-31", stato="abrogato", testo="vero"),
                    iv(
                        "2003-01-01",
                        None,
                        testo="(( ARTICOLO ABROGATO. IL D.LGS. 1/2003 HA CONFERMATO L'ABROGAZIONE ))",
                    ),
                ],
            )
        }
    )
    n = corregge(s)
    x = s["partizioni"][p]["intervalli"][2]
    assert x["stato"] == "abrogato" and "conferma_abrogazione" in x["flag"]
    assert n["T2_conferma_dopo_abrogato_corpo"] == 1


def test_t2_segnaposto_di_abrogazione_e_segnaposto_altro():
    p, q = A + "/art-1", A + "/art-2"
    s = storico(
        parts={
            p: part(p, [iv("2001-01-01", None, testo="((ARTICOLO ABROGATO DAL D.L. 1/2000))")]),
            q: part(
                q,
                [
                    iv("2001-01-01", "2001-12-31", stato="abrogato"),
                    iv("2002-01-01", None, testo="((nota redazionale))"),
                ],
            ),
        }
    )
    corregge(s)
    assert s["partizioni"][p]["intervalli"][0]["stato"] == "abrogato"
    assert s["partizioni"][q]["intervalli"][1]["stato"] == "vigente"
    assert "ricompare_dopo_abrogazione" not in s["partizioni"][q]["intervalli"][1]["flag"]


def test_t2_testo_vero_dopo_abrogato_resta_vigente_con_il_flag_ricompare():
    p = A + "/art-1"
    s = storico(
        parts={
            p: part(
                p,
                [
                    iv("1908-01-01", "1909-12-31", stato="abrogato", testo="originale"),
                    iv("1910-01-01", None, testo="il testo originale ricompare"),
                ],
            )
        }
    )
    n = corregge(s)
    x = s["partizioni"][p]["intervalli"][1]
    assert x["stato"] == "vigente" and "ricompare_dopo_abrogazione" in x["flag"]
    assert n["T2_ricompare_dopo_abrogazione_corpo"] == 1


def test_t2_testo_vuoto_segue_i_figli_se_tutti_abrogati_altrimenti_resta_e_si_conta():
    cap, c1, c2, cap2, d1 = A + "/capo-1", A + "/capo-1/art-1", A + "/capo-1/art-2", A + "/capo-2", A + "/capo-2/art-3"
    s = storico(
        parts={
            cap: part(
                cap,
                [iv("2001-01-01", "2001-12-31", stato="abrogato", testo=""), iv("2002-01-01", None, testo="")],
                tipo="capo",
            ),
            c1: part(c1, [iv("2001-01-01", "2001-12-31"), iv("2002-01-01", None, stato="abrogato")], padre=cap),
            c2: part(c2, [iv("2001-01-01", None, stato="abrogato")], padre=cap),
            cap2: part(
                cap2,
                [iv("2001-01-01", "2001-12-31", stato="abrogato", testo=""), iv("2002-01-01", None, testo="")],
                tipo="capo",
            ),
            d1: part(d1, [iv("2001-01-01", None)], padre=cap2),
        }
    )
    n = corregge(s)
    x = s["partizioni"][cap]["intervalli"][1]
    assert x["stato"] == "abrogato" and "abrogato_per_figli" in x["flag"]
    assert s["partizioni"][cap2]["intervalli"][1]["stato"] == "vigente"
    assert n["T2_vuoto_abrogato_per_figli_corpo"] == 1 and n["T2_vuoto_vigente_dopo_abrogato_corpo"] == 1


def test_t2_un_testo_lungo_con_la_parola_conferma_resta_testo():
    p = A + "/art-1"
    lungo = "comma 1. " * 100 + "((IL D.LGS. 1/2003 HA CONFERMATO L'ABROGAZIONE))"
    s = storico(parts={p: part(p, [iv("2001-01-01", None, testo=lungo)])})
    corregge(s)
    assert s["partizioni"][p]["intervalli"][0]["stato"] == "vigente"
    assert (
        TW.classe_testo("IL D.L. 1/2008 HA CONFERMATO L'ABROGAZIONE DELL'INTERO PROVVEDIMENTO")
        == "conferma_abrogazione"
    )
    assert TW.classe_testo("") == "vuoto" and TW.classe_testo("ciao") == "testo"


def test_t2_negli_annessi_il_contatore_e_a_parte():
    p = A + "/all-1/art-1"
    s = storico(parts={p: part(p, [iv("2001-01-01", None, testo="((HA CONFERMATO L'ABROGAZIONE))")])})
    n = corregge(s)
    assert n["T2_conferma_senza_abrogato_prima_annesso"] == 1


def test_t1_vigente_dopo_l_abrogazione_dell_atto_passa_ad_abrogato_ma_non_il_futuro():
    p = A + "/art-1"
    s = storico(
        parts={
            p: part(
                p,
                [
                    iv("2001-01-01", "2001-12-31"),
                    iv("2010-06-01", None, testo="nuovo"),
                    iv("2030-01-01", None, flag=["futuro"], testo="domani"),
                ],
            )
        }
    )
    n = corregge(s, data_eff="2010-01-01")
    st = [(x["stato"], x["flag"]) for x in s["partizioni"][p]["intervalli"]]
    assert st[0] == ("vigente", []) and st[1] == ("abrogato", ["abrogato_con_l_atto_D3"])
    assert st[2][0] == "vigente"
    assert n["T1_vigente_dopo_abrogazione_atto_corpo"] == 1


def test_data_effettiva():
    v = {"stato": "abrogato", "data_abrogazione": "2009-01-01"}
    assert TW.data_effettiva(v, {"data_abrogazione_ricavata": "2010-01-01"}, True) == "2009-01-01"
    assert TW.data_effettiva({"stato": "abrogato"}, {"data_abrogazione_ricavata": "2010-01-01"}, True) == "2010-01-01"
    assert TW.data_effettiva(v, None, False) is None and TW.data_effettiva({"stato": "vigente"}, None, True) is None


def _r(fonte, ab, regola="non_ricavabile_data_prima_dell_abrogante"):
    return {
        "data_abrogazione_ricavata": None,
        "data_abrogazione_ricavata_fonte": fonte,
        "abrogato_da_ricavato": ab,
        "regola_data_ricavata": regola,
        "abrogazioni_successive": [],
    }


def test_d1_effetto_prima_dell_abrogante_entro_la_soglia():
    di = {"rd-1919-1818": "1919-09-28"}
    r = TW.effetto_prima_dell_abrogante(_r("1919-08-07", "rd-1919-1818"), di, CFG)
    assert (
        r["data_abrogazione_ricavata"] == "1919-08-07" and r["regola_data_ricavata"] == "effetto_prima_dell_abrogante"
    )
    assert r["ricavato_data"] is True and r["data_abrogazione_ricavata_fonte"] == "1919-08-07"
    assert (
        TW.effetto_prima_dell_abrogante(_r("1918-09-28", "rd-1919-1818"), di, CFG)["data_abrogazione_ricavata"]
        == "1918-09-28"
    )
    r = TW.effetto_prima_dell_abrogante(_r("1918-09-27", "rd-1919-1818"), di, CFG)
    assert (
        r["data_abrogazione_ricavata"] is None
        and r["regola_data_ricavata"] == "non_ricavabile_data_prima_dell_abrogante"
    )
    assert (
        TW.effetto_prima_dell_abrogante(_r("1978-03-01", "dpr-2001-482"), {}, CFG)["data_abrogazione_ricavata"] is None
    )


def test_d1_abrogante_fuori_catalogo_prende_il_primo_gennaio_dell_anno_dell_id():
    r = TW.effetto_prima_dell_abrogante(_r("1928-12-31", "dl-1929-143"), {}, CFG)
    assert r["data_abrogazione_ricavata"] == "1928-12-31"
    assert (
        TW.effetto_prima_dell_abrogante(_r("1927-12-31", "dl-1929-143"), {}, CFG)["data_abrogazione_ricavata"] is None
    )


def test_d1_soglia_nella_configurazione_e_regola_spenta():
    di = {"rd-1919-1818": "1919-09-28"}
    c = dict(CFG, date_prima_dell_abrogante={"soglia_giorni": 30, "regola": "effetto_prima_dell_abrogante"})
    assert TW.effetto_prima_dell_abrogante(_r("1919-08-07", "rd-1919-1818"), di, c)["data_abrogazione_ricavata"] is None
    c = dict(CFG, date_prima_dell_abrogante={"soglia_giorni": 0, "regola": "x"})
    x = _r("1919-08-07", "rd-1919-1818")
    assert TW.effetto_prima_dell_abrogante(x, di, c) == x
    x = _r("1919-08-07", "rd-1919-1818", regola="parser_prima_versione_abrogata")
    assert TW.effetto_prima_dell_abrogante(x, di, CFG) == x
    y = _r("1919-08-07", "rd-1919-1818")
    TW.effetto_prima_dell_abrogante(y, di, CFG)
    assert y["data_abrogazione_ricavata"] is None
    assert TW.effetto_prima_dell_abrogante(None, di, CFG) is None


def test_d3_abrogante_regio_da_evento():
    assert TW.abrogante_corretto("dl-1925-1615", {"rdl-1925-1615", "legge-1926-562"}, CFG) == "rdl-1925-1615"
    assert TW.abrogante_corretto("dlgs-1946-538", {"rdlgs-1946-538"}, CFG) == "rdlgs-1946-538"
    assert TW.abrogante_corretto("dl-1925-1615", {"dl-1925-1615", "rdl-1925-1615"}, CFG) is None
    assert TW.abrogante_corretto("dlgs-2010-212", {"dpr-2010-212"}, CFG) is None
    assert TW.abrogante_corretto("rd-1919-1282", {"legge-1919-1282"}, CFG) is None
    assert TW.abrogante_corretto("dl-1925-1615", set(), CFG) is None and TW.abrogante_corretto(None, {"x"}, CFG) is None


def test_d4_evento_con_data_non_plausibile_solo_anno_dell_atto():
    e = {
        "data": None,
        "data_fonte": "1705-06-01",
        "flag": ["data_fonte_non_plausibile"],
        "originale": True,
        "atto": "rd-1865-1652",
    }
    assert TW.anno_atto_evento(e, "rd-1865-1652", CFG) == 1865
    assert TW.anno_atto_evento(e, "rd-1865-1652~000U1652", CFG) == 1865
    assert TW.anno_atto_evento(e, "rd-1900-1", CFG) is None
    assert TW.anno_atto_evento(dict(e, data="1865-06-01"), "rd-1865-1652", CFG) is None
    assert TW.anno_atto_evento(dict(e, flag=[]), "rd-1865-1652", CFG) is None
    assert TW.anno_atto_evento(dict(e, data_fonte="1740-02-29"), "rd-1900-5", CFG) == 1900
    assert not hasattr(TW, "data_evento_ricavata")


def test_d4_limite_inferiore_dalla_data_dell_atto_del_catalogo():
    assert TW.non_prima_del("18611205", CFG) == "1861-12-05" and TW.non_prima_del("1861-12-05", CFG) == "1861-12-05"
    assert (
        TW.non_prima_del(None, CFG) == ""
        and TW.non_prima_del("boh", CFG) == ""
        and TW.non_prima_del("18611305", CFG) == ""
    )
    nessuno = copy.deepcopy(CFG)
    nessuno["data_fonte_non_plausibile"]["limite_inferiore"] = "nessuno"
    assert TW.non_prima_del("18611205", nessuno) == ""


def test_d5b_dal_prima_del_1861_solo_anno_dell_atto_nessuna_data():
    p = "rd-1865-1652/art-1"
    s = storico(
        "rd-1865-1652",
        parts={p: part(p, [iv("1705-06-22", None, flag=["data_fonte_non_plausibile"])], padre="rd-1865-1652")},
    )
    n = corregge(s)
    x = s["partizioni"][p]["intervalli"][0]
    assert x["anno_atto"] == 1865 and x["regola_anno_atto"] == "anno_atto_scarto_160_anni" and x["dal"] == "1705-06-22"
    assert x["dal_ricavato"] == "" and x["regola_dal_ricavato"] == ""
    assert "data_fonte_non_plausibile" in x["flag"] and "anno_atto_scarto_160" in x["flag"]
    assert n["D5b_anno_atto_corpo"] == 1
    s = storico("rd-1865-1652", parts={p: part(p, [iv("1817-01-01", None)], padre="rd-1865-1652")})
    n = corregge(s)
    assert s["partizioni"][p]["intervalli"][0]["anno_atto"] == "" and n["D5b_dal_non_ricavabile_corpo"] == 1


def test_d4_configurazione_valore_e_limite_obbligatori_e_ammessi(tmp_path):
    import yaml

    for sez, chiave, valore, eccezione in (
        ("data_fonte_non_plausibile", "valore", "data", ValueError),
        ("data_fonte_non_plausibile", "limite_inferiore", "boh", ValueError),
        ("data_fonte_non_plausibile", "valore", None, KeyError),
        ("data_fonte_non_plausibile", "limite_inferiore", None, KeyError),
    ):
        c = yaml.safe_load(open(TW.percorso(), encoding="utf-8"))
        if valore is None:
            del c[sez][chiave]
        else:
            c[sez][chiave] = valore
        f = tmp_path / "c.yaml"
        f.write_text(yaml.safe_dump(c), encoding="utf-8")
        with pytest.raises(eccezione):
            TW.carica(str(f))


LETTI = {"legge-1975-486", "dlgs-1992-285", "legge-1990-100", "rdl-1925-1615"}
PN = TW.indice_per_numero(LETTI)


def test_r1_omonimo_letto_di_altro_tipo():
    assert TW.omonimo_letto("legge-1992-285", PN) and not TW.omonimo_letto("legge-1993-285", PN)
    assert (
        not TW.omonimo_letto("dlgs-1992-285", PN) and not TW.omonimo_letto(None, PN) and not TW.omonimo_letto("boh", PN)
    )
    assert TW.omonimo_letto("dl-1925-1615", PN)


def test_r1_abrogante_dall_href_dell_evento():
    assert TW.abrogante_effettivo("legge-1992-285", {"dlgs-1992-285"}, LETTI, PN, CFG) == (
        "dlgs-1992-285",
        "abrogante_href_evento",
        "href",
    )
    assert TW.abrogante_effettivo("legge-1992-285", {"legge-1999-1"}, LETTI, PN, CFG) == (None, "", "senza_href")
    assert (
        TW.abrogante_effettivo("legge-1992-285", {"dlgs-1992-285", "dpr-1992-285"}, LETTI, PN, CFG)[2] == "senza_href"
    )
    assert (
        TW.abrogante_effettivo("legge-1992-285", {"legge-1992-285", "dlgs-1992-285"}, LETTI, PN, CFG)[2]
        == "non_applicabile"
    )
    assert TW.abrogante_effettivo("legge-1990-100", {"dlgs-1990-100"}, LETTI, PN, CFG)[2] == "non_applicabile"
    assert TW.abrogante_effettivo("legge-1993-285", {"dlgs-1993-285"}, LETTI, PN, CFG) == (None, "", "non_applicabile")
    assert TW.abrogante_effettivo("dl-1925-1615", {"rdl-1925-1615"}, LETTI, PN, CFG) == (
        "rdl-1925-1615",
        "abrogante_regio_da_evento",
        "regio",
    )
    fonte = copy.deepcopy(CFG)
    fonte["abrogante_omonimo"]["modo"] = "fonte"
    assert TW.abrogante_effettivo("legge-1992-285", {"dlgs-1992-285"}, LETTI, PN, fonte) == (None, "", "spento")


def test_r1_configurazione_abrogante_omonimo_obbligatoria(tmp_path):
    import yaml

    for sez, chiave, valore, eccezione in (
        ("abrogante_omonimo", "modo", "boh", ValueError),
        ("abrogante_omonimo", "modo", None, KeyError),
        ("abrogante_omonimo", "regola", None, KeyError),
        ("novelle_senza_cambiamento", "modo", "boh", ValueError),
        ("novelle_senza_cambiamento", "flag", None, KeyError),
    ):
        c = yaml.safe_load(open(TW.percorso(), encoding="utf-8"))
        if valore is None:
            del c[sez][chiave]
        else:
            c[sez][chiave] = valore
        f = tmp_path / "c.yaml"
        f.write_text(yaml.safe_dump(c), encoding="utf-8")
        with pytest.raises(eccezione):
            TW.carica(str(f))
    c = yaml.safe_load(open(TW.percorso(), encoding="utf-8"))
    del c["abrogante_omonimo"]
    f = tmp_path / "c.yaml"
    f.write_text(yaml.safe_dump(c), encoding="utf-8")
    with pytest.raises(KeyError):
        TW.carica(str(f))


def test_r3_novella_senza_cambiamento_partizione_e_discendenti():
    a, b = A + "/art-1", A + "/art-1/com-1"
    c, d = A + "/art-2", A + "/art-3"
    s = storico(
        parts={
            a: part(a, [iv("2000-01-01", None)]),
            b: part(b, [iv("2000-01-01", "2004-12-31"), iv("2005-01-01", None, testo="nuovo")], padre=a, tipo="comma"),
            c: part(c, [iv("2000-01-01", None)]),
            d: part(d, [iv("2000-01-01", None)]),
        }
    )
    cambi = TW.cambi_per_data(s)
    assert TW.novella_cambia(b, "2005-01-01", cambi, s) is True
    assert TW.novella_cambia(a, "2005-01-01", cambi, s) is True
    assert TW.novella_cambia(c, "2005-01-01", cambi, s) is False
    assert TW.novella_cambia(b, "2005-01-02", cambi, s) is False
    assert TW.novella_cambia(A + "/all-1/art-1", "2005-01-01", cambi, s) is None
    assert (
        TW.novella_cambia(A, "2005-01-01", cambi, s) is True and TW.novella_cambia(A, "2005-01-02", cambi, s) is False
    )
    assert TW.flag_novella(True, False, CFG) == ["novella_senza_cambiamento"]
    assert (
        TW.flag_novella(True, True, CFG) == []
        and TW.flag_novella(True, None, CFG) == []
        and TW.flag_novella(False, False, CFG) == []
    )
    spento = copy.deepcopy(CFG)
    spento["novelle_senza_cambiamento"]["modo"] = "nessuno"
    assert TW.flag_novella(True, False, spento) == []


def test_r3_finestra_delle_novelle():
    assert TW.finestra_novella("evento_precedente_2010-01-01", "2010-01-16", CFG) == (True, "entro_15_giorni")
    assert TW.finestra_novella("evento_precedente_2010-01-01", "2010-01-17", CFG) == (True, "oltre_15_giorni")
    assert TW.finestra_novella("evento_precedente_2010-01-01", "2010-01-01", CFG) == (True, "entro_15_giorni")
    assert TW.finestra_novella("stessa_data", "2010-01-01", CFG) == (False, "")
    assert TW.finestra_novella(None, "2010-01-01", CFG) == (False, "")


def test_r4_atto_senza_articoli_vigenti_prende_lo_stato_ricavato():
    a1, a2, a3 = A + "/art-1", A + "/art-2", A + "/art-3"
    s = storico(
        parts={
            a1: part(a1, [iv("2001-01-01", "2002-12-31"), iv("2003-01-01", None, stato="abrogato")]),
            a2: part(a2, [iv("2001-01-01", "2005-12-31", fine=["sparita"])]),
            a3: part(a3, [iv("2001-01-01", "2003-12-31"), iv("2004-01-01", None, stato="abrogato")]),
        }
    )
    assert TW.stato_ricavato_atto(s, {"stato": "vigente"}, True, CFG) == (
        "abrogato",
        "2004-01-01",
        "atto_senza_articoli_vigenti",
    )
    s["partizioni"][a2]["intervalli"].append(iv("2006-01-01", None))
    assert TW.stato_ricavato_atto(s, {"stato": "vigente"}, True, CFG) is None
    s["partizioni"][a2]["intervalli"][-1]["flag"] = ["futuro"]
    assert TW.stato_ricavato_atto(s, {"stato": "vigente"}, True, CFG) is None
    s["partizioni"][a2]["intervalli"].pop()
    assert TW.stato_ricavato_atto(s, {"stato": "abrogato"}, True, CFG) is None
    assert TW.stato_ricavato_atto(s, {"stato": "vigente"}, False, CFG) is None
    solo = storico(parts={a2: part(a2, [iv("2001-01-01", "2005-12-31")])})
    assert TW.stato_ricavato_atto(solo, {"stato": "vigente"}, True, CFG) is None


def _scrivi(st, nome, s):
    Path(st).mkdir(parents=True, exist_ok=True)
    with gzip.open(Path(st) / (nome + ".json.gz"), "wt", encoding="utf-8") as g:
        json.dump(s, g)


def _ev(data, atto, originale=False, **k):
    return dict({"data": data, "fonte": "x", "href": None, "atto": atto, "originale": originale}, **k)


def _nov(part_, dal, metodo, atti, testo="testo"):
    return {
        "tipo": {"textualMod": "insertion", "disposto": None},
        "destinazione": "#x",
        "testo": testo,
        "partizione": part_,
        "dal": dal,
        "atti_modificanti": atti,
        "metodo_atti": metodo,
        "fonte_dichiarata": None,
    }


def _esporta(tmp_path, storici, catalogo):
    st = tmp_path / "storico"
    for k, s in storici.items():
        _scrivi(st, k, s)
    camp = tmp_path / "catalogo.tsv"
    with open(camp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(COL)
        for r in catalogo:
            w.writerow(r)
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(st), out=str(out), src="", campione=str(camp)))
    leggi = lambda nome: list(csv.DictReader(open(out / (nome + ".csv"), encoding="utf-8")))
    return out, leggi, json.load(open(out / "MANIFEST.json", encoding="utf-8"))["conteggi"]


def test_esporta_colonne_ricavate_e_nessun_ricavato_dentro_i_campi_della_fonte(tmp_path):
    atto = "rdl-1924-1997"
    p, q = atto + "/art-1", atto + "/art-2"
    ev = [_ev("1924-12-01", None, True), _ev("1925-10-11", "rdl-1925-1615")]
    s = storico(
        atto,
        parts={
            p: part(
                p,
                [
                    iv(
                        "1924-12-01", "1925-10-10", flag=["solo_in_versione_sostituita_stesso_giorno"], fine=["sparita"]
                    ),
                    iv("1925-10-12", None, testo="((HA CONFERMATO L'ABROGAZIONE))"),
                ],
                padre=atto,
            ),
            q: part(q, [iv("1924-12-01", "1925-10-11", fine=["sparita"], stato="vigente")], padre=atto),
        },
        vig={"stato": "abrogato", "data_abrogazione": "1925-10-11", "abrogato_da": "dl-1925-1615"},
        ricav={
            "data_abrogazione_ricavata": "1925-10-11",
            "abrogato_da_ricavato": "dl-1925-1615",
            "regola_data_ricavata": "parser_prima_versione_abrogata",
            "abrogazioni_successive": [],
        },
        eventi=ev,
        novelle=[
            _nov(p, "1925-10-12", "evento_precedente_1925-10-11", ["rdl-1925-1615"]),
            _nov(p, "1925-10-12", "evento_precedente_1925-10-11", ["rdl-1925-1615"]),
            _nov(q, "1925-10-11", "stessa_data", ["rdl-1925-1615"]),
        ],
    )
    out, leggi, n = _esporta(tmp_path, {"PRD_1924_000U1997": s}, [])
    iv_ = {r["id:ID"]: r for r in leggi("nodi_intervallo")}
    r0 = iv_[p + "@1924-12-01#0"]
    assert r0["stato"] == "sostituito_stesso_giorno" and r0["motivo_fine"] == "fine_sparita"
    r1 = iv_[p + "@1925-10-12#1"]
    assert r1["stato"] == "abrogato" and "conferma_abrogazione" in r1["flag:string[]"]
    ab = leggi("archi_abrogato_da")
    assert [
        (x[":END_ID"], x["abrogante_corretto"], x["regola_abrogante_corretto"], x["ricavato:boolean"]) for x in ab
    ] == [("dl-1925-1615", "rdl-1925-1615", "abrogante_regio_da_evento", "true")]
    a = {x["id:ID"]: x for x in leggi("nodi_atto")}[atto]
    assert (a["abrogato_da"], a["abrogato_da_corretto"], a["ricavato:boolean"]) == (
        "dl-1925-1615",
        "rdl-1925-1615",
        "true",
    )
    assert leggi("archi_modifica") == []
    mr = leggi("archi_modifica_ricavata")
    assert [(x[":START_ID"], x[":END_ID"], x[":TYPE"], x["ricavato:boolean"], x["motivo"]) for x in mr] == [
        ("rdl-1925-1615", atto, "MODIFICA", "true", "abrogazione")
    ]
    nv = leggi("archi_novella")
    assert sorted((x["ricavato:boolean"], x["finestra"]) for x in nv) == [
        ("false", ""),
        ("true", "entro_15_giorni"),
        ("true", "entro_15_giorni"),
    ]
    assert n["NOVELLA"] == 3 and n["NOVELLA_righe_identiche"] == 1
    assert n["WP5_Z1_sostituito_stesso_giorno_corpo"] == 1 and n.get("WP5_T2_conferma_dopo_abrogato_corpo", 0) == 0
    assert n["WP5_T2_conferma_senza_abrogato_prima_corpo"] == 1


def test_esporta_auto_abrogazione_tolta_e_modifica_ricavata_da_evento(tmp_path):
    a1, b1 = "legge-1949-681", "dl-2021-73"
    s1 = storico(
        a1,
        parts={a1 + "/art-1": part(a1 + "/art-1", [iv("1949-01-01", None)], padre=a1)},
        vig={"stato": "abrogato", "data_abrogazione": "1975-01-01", "abrogato_da": a1},
        eventi=[_ev("1975-01-01", "legge-1975-103")],
    )
    s2 = storico(
        b1,
        parts={b1 + "/art-1": part(b1 + "/art-1", [iv("2021-01-01", None)], padre=b1)},
        eventi=[_ev("2022-12-29", "legge-2022-197"), _ev("2021-06-01", b1)],
        codice="000U0002",
    )
    out, leggi, n = _esporta(tmp_path, {"PLE_1949_000U0681": s1, "PDL_2021_000U0073": s2}, [])
    assert leggi("archi_abrogato_da") == [] and n["ABROGATO_DA_auto_abrogazione_tolta"] == 1
    mr = sorted((x[":START_ID"], x[":END_ID"], x["motivo"]) for x in leggi("archi_modifica_ricavata"))
    assert mr == [("legge-1975-103", a1, "evento"), ("legge-2022-197", b1, "evento")]
    assert n["MODIFICA_ricavata"] == 2


def test_esporta_modifica_della_fonte_non_si_ricava_due_volte(tmp_path):
    atto, mod = "dl-2021-73", "legge-2022-197"
    s2 = storico(
        atto,
        parts={atto + "/art-1": part(atto + "/art-1", [iv("2021-01-01", None)], padre=atto)},
        eventi=[_ev("2022-12-29", mod)],
    )
    s3 = storico(
        mod,
        parts={mod + "/art-1": part(mod + "/art-1", [iv("2022-01-01", None)], padre=mod)},
        codice="000U0003",
        mod=[
            {
                "tipo": {"textualMod": "insertion", "disposto": None},
                "da": mod,
                "da_frammento": "x",
                "atto_modificato": atto,
                "frammento_modificato": "art_1",
                "testo": "t",
            }
        ],
    )
    out, leggi, n = _esporta(tmp_path, {"PDL_2021_000U0073": s2, "PLE_2022_000U0003": s3}, [])
    assert [(x[":START_ID"], x[":END_ID"]) for x in leggi("archi_modifica")] == [(mod, atto)]
    assert leggi("archi_modifica_ricavata") == [] and n["MODIFICA_ricavata"] == 0


def test_esporta_data_d1_evento_160_e_stato_ricavato(tmp_path):
    atto = "rd-1919-1282"
    s = storico(
        atto,
        parts={atto + "/art-1": part(atto + "/art-1", [iv("1919-01-01", "1919-08-06")], padre=atto)},
        vig={"stato": "abrogato", "data_abrogazione": None, "abrogato_da": "rd-1919-1818"},
        ricav={
            "data_abrogazione_ricavata": "1919-08-07",
            "abrogato_da_ricavato": "rd-1919-1818",
            "regola_data_ricavata": "inizio_prima_versione_con_avviso",
            "abrogazioni_successive": [],
        },
    )
    d = "rd-1865-1652"
    sd = storico(
        d,
        parts={d + "/art-1": part(d + "/art-1", [iv("1705-06-22", None, flag=["data_fonte_non_plausibile"])], padre=d)},
        eventi=[_ev(None, None, True, data_fonte="1705-06-01", flag=["data_fonte_non_plausibile"])],
        codice="000U1652",
    )
    r4 = "legge-1875-10"
    sr = storico(
        r4,
        parts={
            r4 + "/art-1": part(
                r4 + "/art-1", [iv("1875-01-01", "1999-12-31"), iv("2000-01-01", None, stato="abrogato")], padre=r4
            )
        },
        codice="000U0010",
    )
    cat = [["000U1818", "PRD", "1919", "REGIO DECRETO", "19190928", "1818"]]
    out, leggi, n = _esporta(tmp_path, {"PRD_1919_000U1282": s, "PRD_1865_000U1652": sd, "PLE_1875_000U0010": sr}, cat)
    at = {x["id:ID"]: x for x in leggi("nodi_atto")}
    x = at[atto]
    assert (x["data_abrogazione_ricavata"], x["regola_data_ricavata"], x["ricavato:boolean"]) == (
        "1919-08-07",
        "effetto_prima_dell_abrogante",
        "true",
    )
    assert x["data_abrogazione_ricavata_fonte"] == "1919-08-07" and x["data_abrogazione"] == ""
    assert n["Atto_data_effetto_prima_dell_abrogante"] == 1 and n["Atto_data_ricavata_prima_dell_abrogante"] == 1
    y = at[r4]
    assert (
        y["stato_vigenza"],
        y["stato_vigenza_ricavato"],
        y["data_stato_ricavato"],
        y["regola_stato_ricavato"],
        y["ricavato:boolean"],
    ) == ("vigente", "abrogato", "2000-01-01", "atto_senza_articoli_vigenti", "true")
    assert at[d]["ricavato:boolean"] == "false" and at[d]["stato_vigenza_ricavato"] == ""
    ev = [e for e in leggi("nodi_evento") if e["atto"] == d]
    assert (
        ev[0]["data:date"],
        ev[0]["data_fonte"],
        ev[0]["data_ricavata:date"],
        ev[0]["regola_data_ricavata"],
        ev[0]["ricavato:boolean"],
    ) == ("", "1705-06-01", "", "", "true")
    assert (ev[0]["anno_atto:int"], ev[0]["regola_anno_atto"], ev[0]["non_prima_del:date"]) == (
        "1865",
        "anno_atto_scarto_160_anni",
        "",
    )
    i = leggi("nodi_intervallo")
    r = [z for z in i if z["partizione"] == d + "/art-1"][0]
    assert (
        r["dal:date"],
        r["dal_ricavato:date"],
        r["regola_dal_ricavato"],
        r["ricavato:boolean"],
        r["anno_atto:int"],
        r["regola_anno_atto"],
    ) == ("1705-06-22", "", "", "true", "1865", "anno_atto_scarto_160_anni")
    assert n["Evento_anno_atto_ricavato"] == 1 and n["Atto_stato_ricavato_abrogato"] == 1


def test_esporta_righe_di_tutte_le_tabelle_hanno_la_lunghezza_dell_intestazione(tmp_path):
    atto = "legge-2000-1"
    s = storico(
        atto,
        parts={atto + "/art-1": part(atto + "/art-1", [iv("2000-01-01", None)], padre=atto)},
        eventi=[_ev("2005-01-01", "dl-2004-5")],
    )
    out, leggi, n = _esporta(tmp_path, {"PLE_2000_000U0001": s}, [])
    for f in (
        "nodi_atto",
        "nodi_intervallo",
        "nodi_evento",
        "archi_novella",
        "archi_abrogato_da",
        "archi_modifica_ricavata",
    ):
        righe = list(csv.reader(open(out / (f + ".csv"), encoding="utf-8")))
        assert all(len(x) == len(righe[0]) for x in righe), f
    assert {x["id:ID"] for x in leggi("nodi_atto")} == {atto, "dl-2004-5"}


def test_buco_vicino_a_un_non_letto_e_contato_a_parte_anche_con_sparita():
    p, q = A + "/art-1", A + "/art-2"
    s = storico(
        parts={
            p: part(p, [iv("2001-01-01", "2001-12-31", fine=["sparita"]), iv("2003-01-01", None, stato="non_letto")]),
            q: part(q, [iv("2001-01-01", "2001-12-31", fine=["sparita"]), iv("2003-01-01", None, flag=["inserito"])]),
        }
    )
    corregge(s)
    assert s["partizioni"][p]["intervalli"][0]["motivo_fine"] == "seguito_da_non_letto"
    assert s["partizioni"][q]["intervalli"][0]["motivo_fine"] == "fine_sparita"


def test_t2_conferma_dopo_una_conferma_non_e_dopo_abrogato_della_fonte():
    p = A + "/art-1"
    c = "((HA CONFERMATO L'ABROGAZIONE))"
    s = storico(
        parts={
            p: part(
                p,
                [
                    iv("2001-01-01", "2001-12-31", stato="abrogato"),
                    iv("2002-01-01", "2002-12-31", testo=c),
                    iv("2003-01-01", None, testo=c),
                ],
            )
        }
    )
    n = corregge(s)
    assert [x["stato"] for x in s["partizioni"][p]["intervalli"]] == ["abrogato"] * 3
    assert n["T2_conferma_dopo_abrogato_fonte_corpo"] == 1 and n["T2_conferma_altra_posizione_corpo"] == 1


def test_r4_dopo_la_correzione_del_testo_ha_una_regola_a_parte():
    a1 = A + "/art-1"
    s = storico(
        parts={
            a1: part(
                a1,
                [
                    iv("2001-01-01", "2001-12-31", stato="abrogato"),
                    iv("2002-01-01", None, testo="((HA CONFERMATO L'ABROGAZIONE))"),
                ],
            )
        }
    )
    assert TW.stato_ricavato_atto(s, {"stato": "vigente"}, True, CFG) is None
    corregge(s)
    assert TW.stato_ricavato_atto(s, {"stato": "vigente"}, True, CFG, dopo_correzione=True) == (
        "abrogato",
        "2002-01-01",
        "atto_senza_articoli_vigenti_dopo_correzione_testo",
    )


def test_t2_vuoto_con_figli_sparsi_dopo_l_abrogazione_conta_abrogato():
    p, c1, c2 = A + "/art-1", A + "/art-1/co-1", A + "/art-1/co-2"
    s = storico(
        parts={
            p: part(p, [iv("2001-01-01", "2001-12-31", stato="abrogato"), iv("2003-01-01", None, testo="")]),
            c1: part(
                c1,
                [
                    iv("2001-01-01", "2001-12-31", stato="abrogato"),
                    iv("2003-01-01", None, testo="((HA CONFERMATO L'ABROGAZIONE))"),
                ],
                padre=p,
                tipo="comma",
            ),
            c2: part(c2, [iv("2001-01-01", "2001-12-31", stato="abrogato")], padre=p, tipo="comma"),
        }
    )
    corregge(s)
    x = s["partizioni"][p]["intervalli"][1]
    assert x["stato"] == "abrogato" and "abrogato_per_figli" in x["flag"]


def test_r4_dopo_la_correzione_la_data_e_il_limite_superiore_non_la_data_dell_evento():
    base = ("abrogato", "2002-01-01", "atto_senza_articoli_vigenti")
    dopo = ("abrogato", "2002-01-01", "atto_senza_articoli_vigenti_dopo_correzione_testo")
    assert TW.data_stato_e_conferma(base, CFG) == ("2002-01-01", "")
    assert TW.data_stato_e_conferma(dopo, CFG) == ("", "2002-01-01")
    assert TW.data_stato_e_conferma(None, CFG) == ("", "")
    vecchio = copy.deepcopy(CFG)
    vecchio["stato_ricavato"]["data_dopo_correzione"] = "data_stato_ricavato"
    assert TW.data_stato_e_conferma(dopo, vecchio) == ("2002-01-01", "")
    rotto = copy.deepcopy(CFG)
    rotto["stato_ricavato"]["data_dopo_correzione"] = "altro"
    with pytest.raises(ValueError):
        TW.data_stato_e_conferma(dopo, rotto)
    assert CFG["stato_ricavato"]["data_dopo_correzione"] == "data_conferma_abrogazione"


def test_esporta_d4_limite_inferiore_dal_catalogo(tmp_path):
    d = "rd-1865-1652"
    sd = storico(
        d,
        parts={d + "/art-1": part(d + "/art-1", [iv("1865-06-22", None)], padre=d)},
        eventi=[_ev(None, None, True, data_fonte="1705-01-01", flag=["data_fonte_non_plausibile"])],
        codice="000U1652",
    )
    out, leggi, n = _esporta(
        tmp_path, {"PRD_1865_000U1652": sd}, [["000U1652", "PRD", "1865", "REGIO DECRETO", "18651205", "1652"]]
    )
    e = [x for x in leggi("nodi_evento") if x["atto"] == d][0]
    assert (e["data_ricavata:date"], e["anno_atto:int"], e["non_prima_del:date"], e["ricavato:boolean"]) == (
        "",
        "1865",
        "1865-12-05",
        "true",
    )


def test_esporta_r1_abrogante_omonimo_dall_href_o_relazione_saltata(tmp_path):
    a, giusto = "legge-1975-486", "dlgs-1992-285"
    sa = storico(
        a,
        parts={
            a + "/art-1": part(
                a + "/art-1", [iv("1975-01-01", "1992-12-31"), iv("1993-01-01", None, stato="abrogato")], padre=a
            )
        },
        vig={"stato": "abrogato", "data_abrogazione": "1993-01-01", "abrogato_da": "legge-1992-285"},
        eventi=[_ev("1993-01-01", giusto)],
    )
    sg = storico(
        giusto,
        parts={giusto + "/art-1": part(giusto + "/art-1", [iv("1992-04-30", None)], padre=giusto)},
        codice="000U0285",
    )
    b = "legge-1980-5"
    sb = storico(
        b,
        parts={
            b + "/art-1": part(
                b + "/art-1", [iv("1980-01-01", "1999-12-31"), iv("2000-01-01", None, stato="abrogato")], padre=b
            )
        },
        vig={"stato": "abrogato", "data_abrogazione": "2000-01-01", "abrogato_da": "legge-1999-7"},
        eventi=[_ev("2000-01-01", "legge-2000-9")],
        codice="000U0005",
    )
    sd = storico(
        "dpr-1999-7",
        parts={"dpr-1999-7/art-1": part("dpr-1999-7/art-1", [iv("1999-01-01", None)], padre="dpr-1999-7")},
        codice="000U0007",
    )
    out, leggi, n = _esporta(
        tmp_path,
        {"PLE_1975_000U0486": sa, "PDL_1992_000U0285": sg, "PLE_1980_000U0005": sb, "PDP_1999_000U0007": sd},
        [],
    )
    ab = {(x[":START_ID"], x[":END_ID"]): x for x in leggi("archi_abrogato_da")}
    assert (
        ab[(a, "legge-1992-285")]["abrogante_corretto"],
        ab[(a, "legge-1992-285")]["regola_abrogante_corretto"],
        ab[(a, "legge-1992-285")]["ricavato:boolean"],
    ) == (giusto, "abrogante_href_evento", "true")
    assert ab[(b, "legge-1999-7")]["abrogante_corretto"] == ""
    mr = {(x[":START_ID"], x[":END_ID"]): x for x in leggi("archi_modifica_ricavata")}
    assert (giusto, a) in mr and ("legge-1992-285", a) not in mr
    assert mr[(giusto, a)]["motivo"] == "abrogazione" and mr[(giusto, a)]["ricavato:boolean"] == "true"
    assert ("legge-1999-7", b) not in mr and ("dpr-1999-7", b) not in mr and ("legge-2000-9", b) in mr
    assert (
        n["ABROGATO_DA_abrogante_non_letto_omonimo_letto"] == 2
        and n["ABROGATO_DA_omonimo_href"] == 1
        and n["ABROGATO_DA_omonimo_senza_href"] == 1
    )
    assert n["MODIFICA_ricavata_saltata_abrogante_ambiguo"] == 1 and n["MODIFICA_ricavata_abrogante_da_href"] == 1
    at = {x["id:ID"]: x for x in leggi("nodi_atto")}
    assert (at[a]["abrogato_da"], at[a]["abrogato_da_corretto"], at[a]["regola_abrogato_da_corretto"]) == (
        "legge-1992-285",
        giusto,
        "abrogante_href_evento",
    )
    assert n["Atto_abrogante_regio_da_evento"] == 0


def test_esporta_r3_novella_senza_cambiamento_resta_nel_grafo_con_il_flag(tmp_path):
    atto = "legge-2000-1"
    p, q = atto + "/art-1", atto + "/art-2"
    ev = [_ev("2000-01-01", None, True), _ev("2005-03-01", "legge-2005-9")]
    s = storico(
        atto,
        parts={
            p: part(p, [iv("2000-01-01", "2005-03-09"), iv("2005-03-10", None, testo="nuovo")], padre=atto),
            q: part(q, [iv("2000-01-01", None)], padre=atto),
        },
        eventi=ev,
        novelle=[
            _nov(p, "2005-03-10", "evento_precedente_2005-03-01", ["legge-2005-9"]),
            _nov(q, "2005-03-10", "evento_precedente_2005-03-01", ["legge-2005-9"]),
            _nov(q, "2005-03-10", "stessa_data", ["legge-2005-9"]),
        ],
    )
    out, leggi, n = _esporta(tmp_path, {"PLE_2000_000U0001": s}, [])
    nv = sorted(
        (x[":END_ID"], x["metodo_atti"], x["ricavato:boolean"], x["finestra"], x["flag:string[]"])
        for x in leggi("archi_novella")
    )
    assert nv == [
        (p, "evento_precedente_2005-03-01", "true", "entro_15_giorni", ""),
        (q, "evento_precedente_2005-03-01", "true", "entro_15_giorni", "novella_senza_cambiamento"),
        (q, "stessa_data", "false", "", ""),
    ]
    assert (
        n["NOVELLA"] == 3
        and n["NOVELLA_senza_cambiamento"] == 1
        and n["NOVELLA_senza_cambiamento_entro_15_giorni"] == 1
    )
    assert n["NOVELLA_finestra_entro_15_giorni"] == 2


def test_abrogante_dubbio_non_corretti_e_tutti():
    assert TW.abrogante_dubbio(False, None, CFG) == (False, "")
    assert TW.abrogante_dubbio(True, None, CFG) == (True, CFG["abrogante_omonimo_dubbio"]["motivo"])
    assert TW.abrogante_dubbio(True, "dlgs-1992-285", CFG) == (False, "")
    tutti = copy.deepcopy(CFG)
    tutti["abrogante_omonimo_dubbio"]["valore"] = "tutti"
    assert TW.abrogante_dubbio(True, "dlgs-1992-285", tutti)[0] is True
    assert TW.abrogante_dubbio(True, None, tutti)[1] == CFG["abrogante_omonimo_dubbio"]["motivo"]
    assert TW.abrogante_dubbio(False, None, tutti) == (False, "")


def test_abrogante_dubbio_configurazione_obbligatoria(tmp_path):
    import yaml

    for valore, eccezione in (("boh", ValueError), (None, KeyError)):
        c = yaml.safe_load(open(TW.percorso(), encoding="utf-8"))
        if valore is None:
            del c["abrogante_omonimo_dubbio"]["valore"]
        else:
            c["abrogante_omonimo_dubbio"]["valore"] = valore
        f = tmp_path / "c.yaml"
        f.write_text(yaml.safe_dump(c), encoding="utf-8")
        with pytest.raises(eccezione):
            TW.carica(str(f))
    c = yaml.safe_load(open(TW.percorso(), encoding="utf-8"))
    del c["abrogante_omonimo_dubbio"]
    f.write_text(yaml.safe_dump(c), encoding="utf-8")
    with pytest.raises(KeyError):
        TW.carica(str(f))


def test_esporta_abrogante_dubbio_marcato_ed_escluso_dalle_ricavate(tmp_path):
    b = "legge-1980-5"
    sb = storico(
        b,
        parts={
            b + "/art-1": part(
                b + "/art-1", [iv("1980-01-01", "1999-12-31"), iv("2000-01-01", None, stato="abrogato")], padre=b
            )
        },
        vig={"stato": "abrogato", "data_abrogazione": "2000-01-01", "abrogato_da": "legge-1999-7"},
        eventi=[_ev("2000-01-01", "legge-2000-9")],
        codice="000U0005",
    )
    sd = storico(
        "dpr-1999-7",
        parts={"dpr-1999-7/art-1": part("dpr-1999-7/art-1", [iv("1999-01-01", None)], padre="dpr-1999-7")},
        codice="000U0007",
    )
    out, leggi, n = _esporta(tmp_path, {"PLE_1980_000U0005": sb, "PDP_1999_000U0007": sd}, [])
    ab = leggi("archi_abrogato_da")[0]
    assert (ab["abrogante_dubbio:boolean"], ab["motivo_abrogante_dubbio"]) == (
        "true",
        CFG["abrogante_omonimo_dubbio"]["motivo"],
    )
    assert ab[":END_ID"] == "legge-1999-7"
    assert n["ABROGATO_DA_abrogante_dubbio"] == 1
    assert not any(x[":START_ID"] in ("legge-1999-7", "dpr-1999-7") for x in leggi("archi_modifica_ricavata"))
