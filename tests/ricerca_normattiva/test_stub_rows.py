"""Tests for `ricerca_normattiva.grafo_esporta`."""

import argparse
import csv
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ricerca_normattiva import grafo_esporta as GE


def test_righe_stub_lunghe_come_intestazione(tmp_path):
    st = tmp_path / "storico"
    st.mkdir()
    s = {
        "atto": "legge-2000-1",
        "codice": "000U0001",
        "versioni": [{"V": 0}],
        "verde": True,
        "osservato_fino_al": "2026-10-31",
        "vigenza_atto": {"stato": "vigente"},
        "vigenza_ricavata": None,
        "partizioni": {
            "legge-2000-1/art-1": {
                "tipo": "articolo",
                "num": "1",
                "etichetta": "Art. 1",
                "padre": "legge-2000-1",
                "intervalli": [],
            }
        },
        "eventi": [],
        "novelle": [],
        "modifiche_attive": [],
        "citazioni": [
            {
                "partizione": "legge-2000-1/art-1",
                "atto_citato": "legge-1990-7",
                "frammento": "",
                "dal": "2000-01-05",
                "al": None,
                "forme": ["legge 4 gennaio 1990, n. 7"],
                "n_versioni": 1,
                "origine": "testo",
                "motivo_da_atto": None,
            }
        ],
    }
    with gzip.open(st / "PLE_2000_000U0001.json.gz", "wt", encoding="utf-8") as g:
        json.dump(s, g)
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(st), out=str(out), src="", campione=""))
    righe = list(csv.reader(open(out / "nodi_atto.csv", encoding="utf-8")))
    assert any(r[0] == "legge-1990-7" for r in righe[1:])
    assert all(len(r) == len(righe[0]) for r in righe[1:])
