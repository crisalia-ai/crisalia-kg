"""Tests for `ricerca_normattiva.grafo_esporta`, `ricerca_normattiva.storicizza`."""

import argparse
import csv
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ricerca_normattiva import grafo_esporta as GE
from ricerca_normattiva import storicizza as S

COL = ["codice", "tipo", "anno", "denominazione", "data_atto", "numero"]
CON_ANNO = (
    "<p>((PROVVEDIMENTO ABROGATO DAL D.L. LUOGOTENENZIALE 9 AGOSTO 1917, N. 1352 CONVERTITO, SENZA MODIFICAZIONI, "
    "DALLA L. 14 MAGGIO 1922, N. 713))</p>"
)
SENZA_ANNO = (
    "<p>((PROVVEDIMENTO ABROGATO DAL REGIO D.L. 2 MAGGIO, N. 621, CONVERTITO CON MODIFICAZIONI DALLA L. 29 GIUGNO "
    "1922, N. 922))</p>"
)


def test_avvisi_conversione():
    a = S.avvisi_conversione(CON_ANNO.encode())
    assert len(a) == 1
    assert (a[0]["legge"], a[0]["sottotipo"], a[0]["giorno"], a[0]["mese"], a[0]["anno"], a[0]["numero"]) == (
        "legge-1922-713",
        "DECRETO-LEGGE LUOGOTENENZIALE",
        9,
        8,
        1917,
        "1352",
    )
    b = S.avvisi_conversione(SENZA_ANNO)
    assert (b[0]["legge"], b[0]["sottotipo"], b[0]["giorno"], b[0]["mese"], b[0]["anno"], b[0]["numero"]) == (
        "legge-1922-922",
        "REGIO DECRETO-LEGGE",
        2,
        5,
        None,
        "621",
    )
    c = S.avvisi_conversione(
        "((PROVVEDIMENTO ABROGATO DAL D.L.25 GIUGNO 2008, N. 112 CONVERTITO CON MODIFICAZIONI DALLA "
        "L.6 AGOSTO 2008, N. 133 ))"
    )
    assert (c[0]["legge"], c[0]["anno"], c[0]["numero"]) == ("legge-2008-133", 2008, "112")
    d = S.avvisi_conversione(
        "COMMA ABROGATO DAL DECRETO-LEGGE 17 gennaio 1977, n. 3, CONVERTITO CON MODIFICAZIONI DALLA "
        "LEGGE 18 marzo 1977, n. 63."
    )
    assert (d[0]["legge"], d[0]["sottotipo"], d[0]["mese"]) == ("legge-1977-63", "DECRETO-LEGGE", 1)
    assert S.avvisi_conversione("((PROVVEDIMENTO ABROGATO DALLA L. 29 GIUGNO 1922, N. 922))") == []


def _vv(inizio_abr, legge, testo):
    ab = {"stato": "abrogato", "data_abrogazione": None, "abrogato_da": legge}
    return [
        {"V": 0, "inizio": "1919-03-17", "vigenza_atto": {"stato": "vigente"}},
        {"V": 1, "inizio": inizio_abr, "vigenza_atto": ab, "avvisi_conversione": S.avvisi_conversione(testo)},
    ]


def test_vigenza_ricavata_porta_il_decreto_convertito():
    r = S.vigenza_ricavata(_vv("1920-06-10", "legge-1922-922", SENZA_ANNO))
    assert r["abrogato_da_ricavato"] == "legge-1922-922" and r["data_abrogazione_ricavata"] == "1920-06-10"
    assert r["decreto_convertito"]["numero"] == "621" and r["decreto_convertito"]["anno"] is None
    assert "decreto_convertito" not in S.vigenza_ricavata(_vv("1920-06-10", "legge-1922-1", SENZA_ANNO))


def _storico(st, file_, atto, codice, ricavata, abrogato_da):
    s = {
        "atto": atto,
        "codice": codice,
        "versioni": [{"V": 0}, {"V": 1}],
        "verde": True,
        "osservato_fino_al": "2026-10-31",
        "vigenza_atto": {"stato": "abrogato", "data_abrogazione": None, "abrogato_da": abrogato_da},
        "vigenza_ricavata": ricavata,
        "partizioni": {
            atto + "/art-1": {"tipo": "articolo", "num": "1", "etichetta": "Art. 1", "padre": atto, "intervalli": []}
        },
        "eventi": [],
        "novelle": [],
        "modifiche_attive": [],
        "citazioni": [],
    }
    Path(st).mkdir(parents=True, exist_ok=True)
    with gzip.open(Path(st) / (file_ + ".json.gz"), "wt", encoding="utf-8") as g:
        json.dump(s, g)


def test_esportazione_abrogante_decreto_legge(tmp_path):
    st = tmp_path / "storico"
    _storico(
        st,
        "DLL_1916_016U1839",
        "dllgt-1916-1839",
        "016U1839",
        S.vigenza_ricavata(_vv("1917-09-21", "legge-1922-713", CON_ANNO)),
        "legge-1922-713",
    )
    _storico(
        st,
        "DLL_1919_019U0248",
        "dllgt-1919-248",
        "019U0248",
        S.vigenza_ricavata(_vv("1920-06-10", "legge-1922-922", SENZA_ANNO)),
        "legge-1922-922",
    )
    t3 = SENZA_ANNO.replace("2 MAGGIO, N. 621", "3 MARZO, N. 77").replace("N. 922", "N. 900")
    _storico(
        st,
        "DLL_1919_019U0300",
        "dllgt-1919-300",
        "019U0300",
        S.vigenza_ricavata(_vv("1921-06-10", "legge-1922-900", t3)),
        "legge-1922-900",
    )
    t4 = SENZA_ANNO.replace("2 MAGGIO, N. 621", "4 APRILE, N. 88").replace("N. 922", "N. 901")
    _storico(
        st,
        "DLL_1919_019U0301",
        "dllgt-1919-301",
        "019U0301",
        S.vigenza_ricavata(_vv("1922-06-10", "legge-1922-901", t4)),
        "legge-1922-901",
    )
    camp = tmp_path / "catalogo.tsv"
    with open(camp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(COL)
        w.writerow(["017U1352", "DLL", "1917", "DECRETO-LEGGE LUOGOTENENZIALE", "19170809", "1352"])
        w.writerow(["021U0077", "PDL", "1921", "REGIO DECRETO-LEGGE", "19210303", "77"])
        w.writerow(["022U0077", "PDL", "1922", "REGIO DECRETO-LEGGE", "19220303", "77"])
        w.writerow(["021U0088", "PDL", "1921", "REGIO DECRETO-LEGGE", "19210404", "88"])
        w.writerow(["022U0088", "PDL", "1922", "REGIO DECRETO-LEGGE", "19220404", "88"])
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(st), out=str(out), src="", campione=str(camp)))
    a = {r["id:ID"]: r for r in csv.DictReader(open(out / "nodi_atto.csv", encoding="utf-8"))}
    r = a["dllgt-1916-1839"]
    assert (
        r["abrogato_da"],
        r["abrogato_da_ricavato"],
        r["abrogante_conversione"],
        r["abrogante_da_conversione:boolean"],
        r["regola_abrogante_conversione"],
    ) == ("legge-1922-713", "dllgt-1917-1352", "legge-1922-713", "false", "decreto_legge_convertito_anno_scritto")
    r = a["dllgt-1919-248"]
    assert (
        r["abrogato_da_ricavato"],
        r["abrogante_conversione"],
        r["abrogante_da_conversione:boolean"],
        r["regola_abrogante_conversione"],
    ) == ("legge-1922-922", "legge-1922-922", "true", "decreto_legge_non_univoco_0_candidati")
    r = a["dllgt-1919-300"]
    assert (r["abrogato_da_ricavato"], r["abrogante_da_conversione:boolean"], r["regola_abrogante_conversione"]) == (
        "rdl-1921-77",
        "false",
        "decreto_legge_convertito_anno_dal_catalogo",
    )
    r = a["dllgt-1919-301"]
    assert (r["abrogato_da_ricavato"], r["abrogante_da_conversione:boolean"], r["regola_abrogante_conversione"]) == (
        "legge-1922-901",
        "true",
        "decreto_legge_non_univoco_2_candidati",
    )
    ab = [
        (x[":START_ID"], x[":END_ID"], x["fonti:string[]"], x["abrogante_conversione"])
        for x in csv.DictReader(open(out / "archi_abrogato_da.csv", encoding="utf-8"))
    ]
    assert ("dllgt-1916-1839", "dllgt-1917-1352", "vigenza_atto" + GE.SEP + "ricavato", "legge-1922-713") in ab
    assert not any(x[0] == "dllgt-1916-1839" and x[1] == "legge-1922-713" for x in ab)
    assert ("dllgt-1919-248", "legge-1922-922", "vigenza_atto" + GE.SEP + "ricavato", "legge-1922-922") in ab
