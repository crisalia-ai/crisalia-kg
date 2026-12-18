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


def _storico(st, file_, atto, codice, data_fonte, abrogato_da, ricavata):
    s = {
        "atto": atto,
        "codice": codice,
        "versioni": [{"V": 0}, {"V": 1}],
        "verde": True,
        "osservato_fino_al": "2026-10-31",
        "vigenza_atto": {"stato": "abrogato", "data_abrogazione": data_fonte, "abrogato_da": abrogato_da},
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


def _ric(data, ab, regola):
    return {
        "data_abrogazione_ricavata": data,
        "abrogato_da_ricavato": ab,
        "regola_data_ricavata": regola,
        "abrogazioni_successive": [],
    }


def test_funzione_data_prima_dell_abrogante():
    data_di = {"dl-2008-200": "2008-12-22"}
    r = GE.data_prima_dell_abrogante(_ric("1945-12-16", "dl-2008-200", "parser_prima_versione_abrogata"), data_di)
    assert r["data_abrogazione_ricavata"] is None and r["data_abrogazione_ricavata_fonte"] == "1945-12-16"
    assert r["regola_data_ricavata"] == "non_ricavabile_data_prima_dell_abrogante"
    assert "dl-2008-200" in r["motivo_data_ricavata"] and "parser_prima_versione_abrogata" in r["motivo_data_ricavata"]
    r = GE.data_prima_dell_abrogante(_ric("2008-12-01", "dl-2008-200", "parser_prima_versione_abrogata"), data_di)
    assert r["data_abrogazione_ricavata"] is None
    x = _ric("2009-12-16", "dl-2008-200", "parser_prima_versione_abrogata")
    assert GE.data_prima_dell_abrogante(x, data_di) == x
    x = _ric("2008-12-22", "dl-2008-200", "parser_prima_versione_abrogata")
    assert GE.data_prima_dell_abrogante(x, data_di) == x
    r = GE.data_prima_dell_abrogante(_ric("1928-12-31", "dl-1929-143", "parser_prima_versione_abrogata"), data_di)
    assert r["data_abrogazione_ricavata"] is None
    x = _ric("1929-03-01", "dl-1929-143", "parser_prima_versione_abrogata")
    assert GE.data_prima_dell_abrogante(x, data_di) == x
    x = dict(_ric("1920-06-10", "legge-1922-922", "parser_prima_versione_abrogata"), abrogante_da_conversione=True)
    assert GE.data_prima_dell_abrogante(x, data_di) == x
    assert GE.data_prima_dell_abrogante(None, data_di) is None


def test_esportazione_data_prima_dell_abrogante(tmp_path):
    st = tmp_path / "storico"
    _storico(
        st,
        "PLG_1945_045U0181",
        "dlgslgt-1945-181",
        "045U0181",
        "1945-12-16",
        "dl-2008-200",
        _ric("1945-12-16", "dl-2008-200", "parser_prima_versione_abrogata"),
    )
    _storico(
        st,
        "PRD_1926_026U1376",
        "rd-1926-1376",
        "026U1376",
        "2010-12-16",
        "dlgs-2010-212",
        dict(
            _ric("1926-09-10", "rd-1928-2098", "inizio_prima_versione_con_avviso"),
            abrogazioni_successive=[{"dal": "2010-12-16", "abrogato_da": "dlgs-2010-212", "data_parser": "2010-12-16"}],
        ),
    )
    _storico(
        st,
        "PRD_1943_043U0753",
        "dic-1943-753",
        "043U0753",
        "2011-02-10",
        "dpr-2010-248",
        _ric("2011-02-10", "dpr-2010-248", "parser_prima_versione_abrogata"),
    )
    camp = tmp_path / "catalogo.tsv"
    with open(camp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(COL)
        w.writerow(["008G0223", "PDL", "2008", "DECRETO-LEGGE", "20081222", "200"])
        w.writerow(["028U2098", "PRD", "1928", "REGIO DECRETO", "19280831", "2098"])
        w.writerow(["010G0273", "DPR", "2010", "DECRETO DEL PRESIDENTE DELLA REPUBBLICA", "20101213", "248"])
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(st), out=str(out), src="", campione=str(camp)))
    a = {r["id:ID"]: r for r in csv.DictReader(open(out / "nodi_atto.csv", encoding="utf-8"))}
    r = a["dlgslgt-1945-181"]
    assert (
        r["data_abrogazione"],
        r["data_abrogazione_ricavata"],
        r["data_abrogazione_ricavata_fonte"],
        r["regola_data_ricavata"],
    ) == ("1945-12-16", "", "1945-12-16", "non_ricavabile_data_prima_dell_abrogante")
    assert "2008-12-22" in r["motivo_data_ricavata"]
    r = a["rd-1926-1376"]
    assert (r["data_abrogazione_ricavata"], r["abrogato_da_ricavato"], r["data_abrogazione_ricavata_fonte"]) == (
        "",
        "rd-1928-2098",
        "1926-09-10",
    )
    assert "inizio_prima_versione_con_avviso" in r["motivo_data_ricavata"]
    r = a["dic-1943-753"]
    assert (
        r["data_abrogazione_ricavata"],
        r["data_abrogazione_ricavata_fonte"],
        r["motivo_data_ricavata"],
        r["regola_data_ricavata"],
    ) == ("2011-02-10", "", "", "parser_prima_versione_abrogata")
    man = json.load(open(out / "MANIFEST.json", encoding="utf-8"))
    assert json.dumps(man).count("Atto_data_ricavata_prima_dell_abrogante") >= 1
    righe = list(csv.reader(open(out / "nodi_atto.csv", encoding="utf-8")))
    assert all(len(x) == len(righe[0]) for x in righe)
