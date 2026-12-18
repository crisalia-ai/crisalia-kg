"""Tests for `ricerca_normattiva.grafo_esporta`."""

import argparse
import csv
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ricerca_normattiva import grafo_esporta as GE

COL = ["codice", "tipo", "anno", "denominazione", "data_atto", "numero"]


def _iv(dal, al, stato="vigente", flag=None):
    return {
        "dal": dal,
        "al": al,
        "stato": stato,
        "flag": list(flag or []),
        "impronta": "x",
        "testo": [None, "testo", None],
    }


def test_flag_sugli_intervalli_prima_del_1861(tmp_path):
    st = tmp_path / "storico"
    st.mkdir(parents=True)
    a = "rd-1865-1652"
    s = {
        "atto": a,
        "codice": "6501652R",
        "versioni": [{"V": 0}, {"V": 1}],
        "verde": True,
        "osservato_fino_al": "2026-10-31",
        "vigenza_atto": {"stato": "vigente"},
        "vigenza_ricavata": None,
        "partizioni": {
            a + "/art-1": {
                "tipo": "articolo",
                "num": "1",
                "etichetta": "Art. 1",
                "padre": a,
                "intervalli": [_iv("1705-06-22", "2025-05-08"), _iv("2025-05-09", None, "abrogato", ["abrogato"])],
            },
            a + "/art-1/co-1": {
                "tipo": "comma",
                "num": "1",
                "etichetta": "1",
                "padre": a + "/art-1",
                "intervalli": [_iv("1705-06-22", None, flag=["dopo_non_letto"])],
            },
        },
        "eventi": [],
        "novelle": [],
        "modifiche_attive": [],
        "citazioni": [],
    }
    with gzip.open(st / "PRD_1865_6501652R.json.gz", "wt", encoding="utf-8") as g:
        json.dump(s, g)
    camp = tmp_path / "catalogo.tsv"
    with open(camp, "w", encoding="utf-8", newline="") as f:
        csv.writer(f, delimiter="\t").writerow(COL)
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(st), out=str(out), src="", campione=str(camp)))
    iv = {r["id:ID"]: r for r in csv.DictReader(open(out / "nodi_intervallo.csv", encoding="utf-8"))}
    fl = {k: r["flag:string[]"].split(GE.SEP) for k, r in iv.items()}
    assert "data_fonte_non_plausibile" in fl[a + "/art-1@1705-06-22#0"]
    assert iv[a + "/art-1@1705-06-22#0"]["dal:date"] == "1705-06-22"
    assert "data_fonte_non_plausibile" not in fl[a + "/art-1@2025-05-09#1"]
    co = fl[a + "/art-1/co-1@1705-06-22#0"]
    assert "data_fonte_non_plausibile" in co and "dopo_non_letto" in co
    assert iv[a + "/art-1/co-1@1705-06-22#0"]["dopo_non_letto:boolean"] == "true"
    man = json.load(open(out / "MANIFEST.json", encoding="utf-8"))
    assert "Intervallo_data_fonte_non_plausibile" in json.dumps(man)
