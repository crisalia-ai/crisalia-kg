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


def test_citazioni_ferme(tmp_path):
    st = tmp_path / "storico"
    _storico(
        st,
        "PRD_1942_042U0262",
        "rd-1942-262",
        [("rd-1942-262/lib-1", "rd-1942-262"), ("rd-1942-262/lib-1/art-125", "rd-1942-262/lib-1")],
        codice="042U0262",
    )
    _storico(
        st,
        "PLE_2000_000U0001",
        "legge-2000-1",
        [("legge-2000-1/art-1", "legge-2000-1")],
        [
            ("legge-2000-1/art-1", "rd-1942-262", "art_125", "art. 125 del codice civile"),
            ("legge-2000-1/art-1", "rd-1942-262", "art_999", "art. 999 del codice civile"),
            ("legge-2000-1/art-1", "dl-1990-5", "", "decreto-legge 3 gennaio 1990, n. 5"),
            ("legge-2000-1/art-1", "legge-1990-7", "", "legge 4 gennaio 1990, n. 7"),
        ],
    )
    camp = tmp_path / "catalogo.tsv"
    with open(camp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(COL)
        w.writerow(["990U0007", "PLE", "1990", "LEGGE", "19900104", "7"])
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(st), out=str(out), src="", campione=str(camp)))
    righe = list(csv.DictReader(open(out / "archi_cita.csv", encoding="utf-8")))
    c = {(r[":END_ID"], r["riferimento"]): r for r in righe}
    r = c[("rd-1942-262/lib-1/art-125", "")]
    assert (r["stato"], r["regola_destinazione"], r["causa_non_risolta"]) == (
        "risolta",
        "partizione_in_contenitore",
        "",
    )
    r = c[("rd-1942-262", "art-999")]
    assert (r["stato"], r["causa_non_risolta"], r["nel_catalogo"]) == ("non_risolta", "partizione_assente", "")
    r = c[("dl-1990-5", "")]
    assert (r["causa_non_risolta"], r["nel_catalogo"]) == ("atto_non_letto", "false")
    r2 = c[("legge-1990-7", "")]
    assert (r2["causa_non_risolta"], r2["nel_catalogo"]) == ("atto_non_letto", "true")
    assert r["stato"] == r2["stato"] == "risolta"
    man = json.load(open(out / "MANIFEST.json"))["conteggi"]
    assert (
        man["CITA_regola_partizione_in_contenitore"],
        man["CITA_causa_partizione_assente"],
        man["CITA_causa_atto_non_letto"],
    ) == (1, 1, 2)
