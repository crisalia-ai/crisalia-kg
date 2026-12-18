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

A = "legge-2000-1/art-1"


def test_proprieta_dopo_non_letto(tmp_path):
    ctx = _scrivi(tmp_path, [(None, "20091231", {A: _p("a")}, None), ("20100101", "20261031", {A: _p("a2")}, None)])
    (Path(ctx["L"]) / "stor" / "V0.json.gz").unlink()
    S.storicizza_atto({}, ctx)
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(tmp_path / "storico"), out=str(out), src="", campione=""))
    iv = [
        (r["stato"], r["dopo_non_letto:boolean"])
        for r in csv.DictReader(open(out / "nodi_intervallo.csv", encoding="utf-8"))
    ]
    assert iv == [("non_letto", "false"), ("vigente", "true")]
