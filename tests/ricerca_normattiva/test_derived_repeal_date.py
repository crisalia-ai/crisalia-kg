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


def _p(testo, vig=None, padre="legge-2000-1"):
    return ["articolo", "1", "Art. 1", None, testo, None, vig, padre]


def _scrivi(tmp_path, versioni, espressione="2000-01-05"):
    L = tmp_path / "lavoro" / "PLE_2000_000U0001"
    (L / "stor").mkdir(parents=True)
    (L / "akn").mkdir()
    (L / "registro.yaml").write_text(
        json.dumps({"atti": [{"estremi": {"tipo": "legge", "data": "2000-01-01", "numero": "1"}}]})
    )
    ver = []
    for j, (ini, R, parts, vig) in enumerate(versioni):
        ver.append({"V": j, "inizio": ini, "R": R})
        rec = {
            "j": j,
            "V": j,
            "inizio": S.iso(ini),
            "R": S.iso(R),
            "data_espressione": espressione,
            "partizioni": parts,
            "vigenza_atto": vig,
            "ref": [],
            "ins": {},
        }
        with gzip.open(L / "stor" / ("V%d.json.gz" % j), "wt", encoding="utf-8") as f:
            json.dump(rec, f)
    (L / "akn" / ("000U0001_%s.xml" % versioni[-1][1])).write_bytes(b"<akomaNtoso/>")
    return {"L": str(L), "D": str(tmp_path), "id": "legge-2000-1", "codice": "000U0001", "ver": ver}


A1, AU = "legge-2000-1/art-1", "legge-2000-1/art-unico"


def test_rinumerazione_data_ricavata_dall_inizio_della_versione_con_l_avviso(tmp_path):
    ab = {"stato": "abrogato", "data_abrogazione": None, "abrogato_da": "legge-2025-56"}
    ctx = _scrivi(
        tmp_path,
        [
            (None, "20250508", {AU: _p("testo")}, None),
            ("20250509", "20261031", {A1: _p("((PROVVEDIMENTO ABROGATO))", ab)}, ab),
        ],
    )
    st = S.storicizza_atto({}, ctx)
    assert st["vigenza_atto"]["data_abrogazione"] is None
    r = st["vigenza_ricavata"]
    assert r["data_abrogazione_ricavata"] == "2025-05-09" and r["abrogato_da_ricavato"] == "legge-2025-56"
    assert r["regola_data_ricavata"] == "inizio_prima_versione_con_avviso" and r["abrogazioni_successive"] == []
    assert [x["stato"] for x in st["intervalli_atto"]] == ["vigente", "abrogato"] and st["intervalli_atto"][1][
        "dal"
    ] == "2025-05-09"


def test_abrogante_e_data_dalla_stessa_versione_e_successive(tmp_path):
    v1 = {"stato": "abrogato", "data_abrogazione": "1909-07-13", "abrogato_da": "legge-1909-364"}
    v2 = {"stato": "abrogato", "data_abrogazione": "1909-07-13", "abrogato_da": "dl-2008-200"}
    ctx = _scrivi(
        tmp_path,
        [
            (None, "19090712", {A1: _p("t")}, None),
            ("19090713", "20091215", {AU: _p("avviso", v1)}, v1),
            ("20091216", "20261031", {A1: _p("avviso 2", v2)}, v2),
        ],
        espressione="1908-07-01",
    )
    r = S.storicizza_atto({}, ctx)["vigenza_ricavata"]
    assert (r["data_abrogazione_ricavata"], r["abrogato_da_ricavato"]) == ("1909-07-13", "legge-1909-364")
    assert r["regola_data_ricavata"] == "parser_prima_versione_abrogata" and r["versione_ricavata"] == 1
    assert r["abrogazioni_successive"] == [
        {"dal": "2009-12-16", "abrogato_da": "dl-2008-200", "data_parser": "1909-07-13"}
    ]


def test_mai_una_data_inventata(tmp_path):
    ab = {"stato": "abrogato", "data_abrogazione": None, "abrogato_da": "dl-2008-200"}
    ctx = _scrivi(tmp_path, [(None, "20261031", {A1: _p("avviso", ab)}, ab)])
    r = S.storicizza_atto({}, ctx)["vigenza_ricavata"]
    assert (
        r["data_abrogazione_ricavata"] is None
        and r["regola_data_ricavata"] == "non_ricavabile_abrogato_dalla_prima_versione"
    )
    ctx2 = _scrivi(tmp_path / "b", [(None, "20261031", {A1: _p("t")}, None)])
    assert S.storicizza_atto({}, ctx2)["vigenza_ricavata"] is None


def test_esportazione_colonne_ricavate(tmp_path):
    ab = {"stato": "abrogato", "data_abrogazione": None, "abrogato_da": "legge-2025-56"}
    ctx = _scrivi(
        tmp_path, [(None, "20250508", {AU: _p("testo")}, None), ("20250509", "20261031", {A1: _p("avviso", ab)}, ab)]
    )
    S.storicizza_atto({}, ctx)
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(tmp_path / "storico"), out=str(out), src="", campione=""))
    r = next(x for x in csv.DictReader(open(out / "nodi_atto.csv", encoding="utf-8")) if x["id:ID"] == "legge-2000-1")
    assert r["data_abrogazione"] == "" and r["data_abrogazione_ricavata"] == "2025-05-09"
    assert (
        r["abrogato_da_ricavato"] == "legge-2025-56" and r["regola_data_ricavata"] == "inizio_prima_versione_con_avviso"
    )
