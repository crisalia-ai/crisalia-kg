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


def _storico(cartella, file_, atto, partizioni, citazioni=(), codice="000U0001"):
    s = {
        "atto": atto,
        "codice": codice,
        "versioni": [{"V": 0}],
        "verde": True,
        "osservato_fino_al": "2026-10-31",
        "vigenza_atto": {"stato": "vigente"},
        "vigenza_ricavata": None,
        "partizioni": {
            p: {"tipo": "articolo", "num": p.rsplit("-", 1)[-1], "etichetta": p, "padre": padre, "intervalli": []}
            for p, padre in partizioni
        },
        "eventi": [],
        "novelle": [],
        "modifiche_attive": [],
        "citazioni": [
            {
                "partizione": p,
                "atto_citato": a,
                "frammento": f,
                "dal": "2000-01-05",
                "al": None,
                "forme": [fo],
                "n_versioni": 1,
                "origine": "testo",
                "motivo_da_atto": None,
            }
            for p, a, f, fo in citazioni
        ],
    }
    Path(cartella).mkdir(parents=True, exist_ok=True)
    with gzip.open(Path(cartella) / (file_ + ".json.gz"), "wt", encoding="utf-8") as g:
        json.dump(s, g)


def _esporta(tmp_path, righe_catalogo=()):
    camp = ""
    if righe_catalogo:
        camp = str(tmp_path / "catalogo.tsv")
        with open(camp, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t")
            w.writerow(COL)
            w.writerows(righe_catalogo)
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(tmp_path / "storico"), out=str(out), src="", campione=camp))
    return out


def _righe(out, nome):
    return list(csv.DictReader(open(Path(out) / (nome + ".csv"), encoding="utf-8")))


def test_letto_solo_con_partizioni(tmp_path):
    st = tmp_path / "storico"
    _storico(
        st,
        "PLE_2000_000U0001",
        "legge-2000-1",
        [("legge-2000-1/art-1", "legge-2000-1")],
        [("legge-2000-1/art-1", "legge-1990-7", "", "legge 4 gennaio 1990, n. 7")],
    )
    _storico(st, "PDL_2003_003G0303", "dl-2003-269", [], codice="003G0303")
    out = _esporta(tmp_path)
    a = {r["id:ID"]: (r["letto:boolean"], r["stato_vigenza"], r["lettura"]) for r in _righe(out, "nodi_atto")}
    assert a == {
        "legge-2000-1": ("true", "vigente", "letta"),
        "dl-2003-269": ("false", "", "nessuna_versione_letta"),
        "legge-1990-7": ("false", "", "non_letto"),
    }
    man = json.load(open(out / "MANIFEST.json"))["conteggi"]
    assert (man["Atto"], man["Atto_non_letto"], man["Atto_nessuna_versione_letta"]) == (3, 1, 1)
