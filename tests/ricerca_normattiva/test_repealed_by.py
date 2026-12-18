"""Tests for `ricerca_normattiva.grafo_esporta`, `ricerca_normattiva.storicizza`."""

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from test_derived_repeal_date import _p, _scrivi

from ricerca_normattiva import grafo_esporta as GE
from ricerca_normattiva import storicizza as S

A1, AU = "legge-2000-1/art-1", "legge-2000-1/art-unico"


def test_archi_abrogato_da(tmp_path):
    v1 = {"stato": "abrogato", "data_abrogazione": "1909-07-13", "abrogato_da": "legge-1909-364"}
    v2 = {"stato": "abrogato", "data_abrogazione": "1909-07-13", "abrogato_da": "dl-2008-200"}
    ctx = _scrivi(
        tmp_path,
        [
            (None, "19090712", {A1: _p("t")}, None),
            ("19090713", "20091215", {AU: _p("avviso", v1)}, v1),
            ("20091216", "20261031", {A1: _p("avviso 2", v2)}, v2),
        ],
    )
    S.storicizza_atto({}, ctx)
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(tmp_path / "storico"), out=str(out), src="", campione=""))
    ab = [
        (r[":START_ID"], r[":END_ID"], r["data:date"], r["origine"], r["fonti:string[]"])
        for r in csv.DictReader(open(out / "archi_abrogato_da.csv", encoding="utf-8"))
    ]
    assert ab == [
        ("legge-2000-1", "dl-2008-200", "1909-07-13", "avviso_abrogazione", "vigenza_atto\u001fabrogazione_successiva"),
        ("legge-2000-1", "legge-1909-364", "1909-07-13", "avviso_abrogazione", "ricavato"),
    ]
    atti = {r["id:ID"]: r["letto:boolean"] for r in csv.DictReader(open(out / "nodi_atto.csv", encoding="utf-8"))}
    assert atti == {"legge-2000-1": "true", "dl-2008-200": "false", "legge-1909-364": "false"}
