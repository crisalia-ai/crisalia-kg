"""Tests for `ricerca_normattiva.dividi_campione`, `ricerca_normattiva.grafo_esporta`, `ricerca_normattiva.impronta`
and other modules.
"""

import argparse
import csv
import gzip
import json
import os
import sys
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "src"))
from ricerca_normattiva import dividi_campione as DC
from ricerca_normattiva import grafo_esporta as GE
from ricerca_normattiva import impronta as IM
from ricerca_normattiva import manifest_lettura as ML
from ricerca_normattiva import marca_atti as MA

COLONNE = [
    "codice",
    "tipo",
    "anno",
    "decennio",
    "strato",
    "N_strato",
    "n_strato",
    "peso",
    "denominazione",
    "data_atto",
    "numero",
    "gu",
    "cartella",
    "n_versioni",
    "bytes_xml",
    "zip",
]


def _campione(p, righe):
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write("# prova\n")
        w = csv.DictWriter(f, fieldnames=COLONNE, delimiter="\t")
        w.writeheader()
        for r in righe:
            w.writerow({c: r.get(c, "") for c in COLONNE})


def _riga(tipo, anno, codice, bytes_xml=10, data="20000101", numero="1"):
    return {
        "codice": codice,
        "tipo": tipo,
        "anno": anno,
        "bytes_xml": bytes_xml,
        "data_atto": data,
        "numero": numero,
        "gu": "2000-01-02",
    }


def _storico(atto, codice, citazioni=(), vig=None, novelle=(), eventi=()):
    pid = atto + "/art-1"
    return {
        "atto": atto,
        "codice": codice,
        "vigenza_atto": vig or {},
        "versioni": [{"V": 0}],
        "verde": True,
        "osservato_fino_al": "2026-10-31",
        "partizioni": {
            pid: {
                "tipo": "articolo",
                "num": "1",
                "etichetta": "Art. 1",
                "padre": atto,
                "intervalli": [
                    {
                        "dal": "2000-01-05",
                        "al": None,
                        "stato": "vigente",
                        "flag": [],
                        "testo": [None, "testo", None],
                        "impronta": "ab",
                    }
                ],
            }
        },
        "eventi": list(eventi),
        "novelle": list(novelle),
        "modifiche_attive": [],
        "citazioni": list(citazioni),
    }


def _scrivi_storici(d, storici):
    os.makedirs(d, exist_ok=True)
    for k, s in storici.items():
        with gzip.open("%s/%s.json.gz" % (d, k), "wt", encoding="utf-8") as f:
            json.dump(s, f)


def test_esporta_disambigua_stub_e_manifest(tmp_path):
    c1 = {
        "partizione": "legge-2000-1/art-1",
        "atto_citato": "dl-1999-5",
        "frammento": "",
        "forme": ["d.l. 5/1999"],
        "dal": "2000-01-05",
        "al": None,
    }
    st = {
        "PLE_2000_000U0001": _storico("legge-2000-1", "000U0001", [c1]),
        "PLE_2000_000U0002": _storico("legge-2000-1", "000U0002"),
        "PLE_2000_000U0003": _storico(
            "legge-2000-3",
            "000U0003",
            vig={"stato": "abrogato", "data_abrogazione": "2010-01-01", "abrogato_da": "dl-2009-9"},
        ),
    }
    _scrivi_storici(tmp_path / "storico", st)
    _campione(
        tmp_path / "c.tsv",
        [
            _riga("PLE", "2000", "000U0001"),
            _riga("PLE", "2000", "000U0002", data="20000301"),
            _riga("PLE", "2000", "000U0003"),
        ],
    )
    out = tmp_path / "grafo" / "csv"
    GE.esporta(
        argparse.Namespace(storici=str(tmp_path / "storico"), out=str(out), src="", campione=str(tmp_path / "c.tsv"))
    )
    man = json.load(open(out / "MANIFEST.json"))
    assert man["disambiguati"] == 1 and man["atti_letti"] == 3 and man["atti_non_letti"] == 2
    atti = {r["id:ID"]: r for r in csv.DictReader(open(out / "nodi_atto.csv", encoding="utf-8"))}
    assert set(atti) == {"legge-2000-1", "legge-2000-1~000U0002", "legge-2000-3", "dl-1999-5", "dl-2009-9"}
    assert (
        atti["legge-2000-1~000U0002"]["id_canonico"] == "legge-2000-1"
        and atti["legge-2000-1~000U0002"]["disambiguato:boolean"] == "true"
    )
    assert atti["dl-1999-5"]["letto:boolean"] == "false"
    assert (
        atti["legge-2000-3"]["data_abrogazione"] == "2010-01-01" and atti["legge-2000-3"]["abrogato_da"] == "dl-2009-9"
    )
    cita = list(csv.DictReader(open(out / "archi_cita.csv", encoding="utf-8")))
    assert [(r[":START_ID"], r[":END_ID"], r["stato"]) for r in cita] == [
        ("legge-2000-1/art-1", "dl-1999-5", "risolta")
    ]
    assert set(man["csv"]) == {os.path.basename(p) for p in out.glob("*.csv")}
    assert (tmp_path / "grafo" / "DISAMBIGUATI.tsv").exists() and (
        tmp_path / "grafo" / "novelle_senza_destinazione.tsv"
    ).exists()


def test_esporta_due_volte_stessi_csv(tmp_path):
    st = {"PLE_2000_000U0001": _storico("legge-2000-1", "000U0001")}
    _scrivi_storici(tmp_path / "storico", st)
    shas = []
    for n in ("g1", "g2"):
        out = tmp_path / n / "csv"
        GE.esporta(argparse.Namespace(storici=str(tmp_path / "storico"), out=str(out), src="", campione=""))
        shas.append(json.load(open(out / "MANIFEST.json"))["csv"])
    assert shas[0] == shas[1]


def test_manifest_intero_e_incrementale(tmp_path):
    _campione(tmp_path / "c.tsv", [_riga("PLE", "2000", "000U0001"), _riga("PLE", "2000", "000U0002")])
    nuova = tmp_path / "lettura"
    (nuova / "atti").mkdir(parents=True)
    (nuova / "storico").mkdir()
    (nuova / "atti" / "PLE_2000_000U0001.json").write_text("{}")
    with pytest.raises(SystemExit) as e:
        ML.unisci(str(nuova), str(tmp_path / "c.tsv"), str(tmp_path / "u0"))
    assert e.value.code == 3
    (nuova / "atti" / "PLE_2000_000U0002.json").write_text('{"verde": true}')
    with gzip.open(nuova / "storico" / "PLE_2000_000U0002.json.gz", "wt") as f:
        f.write('{"atto": "legge-2000-2"}')
    n = ML.unisci(str(nuova), str(tmp_path / "c.tsv"), str(tmp_path / "u"), etichetta="abc")
    assert n == {"abc": 2, "senza_storico": 1}
    m = list(csv.DictReader(open(tmp_path / "u" / "MANIFEST_LETTURA.tsv", encoding="utf-8"), delimiter="\t"))
    assert [r["chiave"] for r in m] == ["PLE_2000_000U0001", "PLE_2000_000U0002"]
    assert m[0]["sha256_storico"] == "-" and len(m[1]["sha256_storico"]) == 64 and len(m[0]["sha256_atto"]) == 64
    assert os.path.islink(tmp_path / "u" / "storico" / "PLE_2000_000U0002.json.gz")
    (tmp_path / "tocc.tsv").write_text("chiave\tmotivi\nPLE_2000_000U0002\tx\n")
    n2 = ML.unisci(
        str(nuova),
        str(tmp_path / "c.tsv"),
        str(tmp_path / "u2"),
        etichetta="B9",
        base=str(tmp_path / "u"),
        toccati_tsv=str(tmp_path / "tocc.tsv"),
    )
    assert n2 == {"abc": 1, "B9": 1, "senza_storico": 1}


def test_marca_dagli_atti(tmp_path):
    (tmp_path / "atti").mkdir()
    (tmp_path / "storico").mkdir()
    (tmp_path / "atti" / "B.json").write_text('{"verde": true}')
    (tmp_path / "atti" / "A.json").write_text('{"verde": false, "versioni": []}')
    assert MA.righe_dagli_atti(str(tmp_path)) == [{"chiave": "A", "ok": "False"}, {"chiave": "B", "ok": "True"}]
    with gzip.open(tmp_path / "storico" / "B.json.gz", "wt") as f:
        f.write('{"schema": "x", "atto": "legge-2000-2", "codice": "c"}')
    n = MA.marca(
        [{"chiave": "B", "ok": "True"}, {"chiave": "Z", "ok": "True"}], str(tmp_path), "", str(tmp_path / "m.tsv")
    )
    assert n == {"atti": 1, "verdi": 1, "rossi": 0, "senza_storico": 1}
    assert open(tmp_path / "m.tsv", encoding="utf-8").read().splitlines()[1] == "legge-2000-2\tB\ttrue\t\t"


def test_dividi_campione(tmp_path):
    _campione(
        tmp_path / "c.tsv",
        [_riga("PLE", "2000", "1", 5), _riga("PLE", "2000", "2", 80 * 10**6), _riga("PLE", "2000", "3", 9)],
    )
    assert DC.dividi(str(tmp_path / "c.tsv"), str(tmp_path)) == {"SM": 2, "G": 1}
    sm = [
        l.split("\t")[0]
        for l in open(tmp_path / "campione_SM.tsv", encoding="utf-8")
        if not l.startswith(("#", "codice"))
    ]
    assert sm == ["3", "1"]
    (tmp_path / "t.tsv").write_text("chiave\tmotivi\nPLE_2000_1\tx\n")
    assert DC.dividi(str(tmp_path / "c.tsv"), str(tmp_path), toccati=str(tmp_path / "t.tsv")) == {"SM": 1, "G": 0}


def test_impronta_righe_e_valori():
    class D:
        def __str__(self):
            return "2000-01-05"

    assert IM.val([D(), 1, None]) == ["2000-01-05", 1, None]
    a = IM.riga([["Atto"], {"id": "x", "b": 1}])
    assert a == IM.riga([["Atto"], {"b": 1, "id": "x"}]) and a != IM.riga([["Atto"], {"id": "y", "b": 1}])


def test_grandi_si_importa():
    from ricerca_normattiva import grandi

    assert callable(grandi.main)
