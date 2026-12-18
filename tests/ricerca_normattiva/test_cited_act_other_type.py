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


def test_tipo_diverso_con_la_prova_della_data(tmp_path):
    st = tmp_path / "storico"
    _storico(st, "PRD_1923_023U1054", "rd-1923-1054", [("rd-1923-1054/art-1", "rd-1923-1054")], codice="023U1054")
    _storico(
        st,
        "PLE_2000_000U0001",
        "legge-2000-1",
        [("legge-2000-1/art-1", "legge-2000-1")],
        [
            ("legge-2000-1/art-1", "rdl-1923-1054", "art_1", "R. decreto-legge 6 maggio 1923, n. 1054, articolo 1"),
            ("legge-2000-1/art-1", "rdl-1923-1054", "", "R. decreto-legge 7 maggio 1923, n. 1054"),
            ("legge-2000-1/art-1", "dlgs-1923-5", "", "decreto 6 maggio 1923, n. 5"),
        ],
    )
    _storico(st, "PRD_1923_023U0005", "rd-1923-5", [("rd-1923-5/art-1", "rd-1923-5")], codice="023U0005")
    out = _esporta(
        tmp_path,
        [
            ("023U1054", "PRD", "1923", "REGIO DECRETO", "19230506", "1054"),
            ("023U0005", "PRD", "1923", "REGIO DECRETO", "19230506", "5"),
            ("023U0006", "PDL", "1923", "DECRETO LEGISLATIVO", "19230506", "5"),
        ],
    )
    c = sorted(
        (r[":END_ID"], r["stato"], r["destinazione_fonte"], r["regola_destinazione"], r["candidato_tipo_diverso"])
        for r in _righe(out, "archi_cita")
    )
    assert c == [
        ("dlgs-1923-5", "risolta", "", "", ""),
        ("rd-1923-1054/art-1", "risolta", "rdl-1923-1054/art-1", "tipo_da_catalogo_data_scritta", ""),
        ("rdl-1923-1054", "risolta", "", "", "rd-1923-1054"),
    ]
    man = json.load(open(out / "MANIFEST.json"))["conteggi"]
    assert (man["CITA_tipo_da_catalogo_data_scritta"], man["CITA_candidato_tipo_diverso_senza_prova"]) == (1, 1)
