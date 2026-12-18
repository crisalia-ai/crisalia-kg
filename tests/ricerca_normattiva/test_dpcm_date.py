"""Tests for `ricerca_normattiva.cita_ripetuti`, `ricerca_normattiva.grafo_esporta`."""

import argparse
import csv
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ricerca_normattiva import cita_ripetuti as CR
from ricerca_normattiva import grafo_esporta as GE

COL = ["codice", "tipo", "anno", "denominazione", "data_atto", "numero"]
DPCM = "DECRETO DEL PRESIDENTE DEL CONSIGLIO DEI MINISTRI"


def _storico(cartella, file_, atto, codice, partizioni, citazioni=()):
    s = {
        "atto": atto,
        "codice": codice,
        "versioni": [{"V": 0}],
        "verde": True,
        "osservato_fino_al": "2026-10-31",
        "vigenza_atto": {"stato": "vigente"},
        "vigenza_ricavata": None,
        "partizioni": {
            p: {"tipo": "articolo", "num": p.rsplit("-", 1)[-1], "etichetta": p, "padre": atto, "intervalli": []}
            for p in partizioni
        },
        "eventi": [],
        "novelle": [],
        "modifiche_attive": [],
        "citazioni": [
            {
                "partizione": p,
                "atto_citato": a,
                "frammento": f,
                "dal": "2000-04-26",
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


def _esporta(tmp_path, righe_catalogo):
    camp = str(tmp_path / "catalogo.tsv")
    with open(camp, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(COL)
        w.writerows(righe_catalogo)
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(tmp_path / "storico"), out=str(out), src="", campione=camp))
    return out


def test_dpcm_letto_ha_la_data_e_la_citazione_passa_al_dpcm(tmp_path):
    st = tmp_path / "storico"
    _storico(st, "PCM_DPC_1994_095G0131", "dpcm-1994-770", "095G0131", ["dpcm-1994-770/art-1"])
    _storico(
        st,
        "PLE_2000_000G0083",
        "legge-2000-83",
        "000G0083",
        ["legge-2000-83/art-1"],
        [
            (
                "legge-2000-83/art-1",
                "dec-1994-770",
                "",
                "decreto del Presidente del Consiglio dei Ministri 27 ottobre 1994, n. 770",
            ),
            ("legge-2000-83/art-1", "dec-1994-770", "art_1", "D.P.C.M. 27 ottobre 1994, n. 770, articolo 1"),
        ],
    )
    out = _esporta(
        tmp_path,
        [
            ("095G0131", "PCM_DPC", "1994", DPCM, "19941027", "770"),
            ("000G0083", "PLE", "2000", "LEGGE", "20000330", "83"),
        ],
    )
    c = sorted(
        (r[":END_ID"], r["stato"], r["destinazione_fonte"], r["regola_destinazione"], r["candidato_tipo_diverso"])
        for r in csv.DictReader(open(out / "archi_cita.csv", encoding="utf-8"))
    )
    assert c == [
        ("dpcm-1994-770", "risolta", "dec-1994-770", "tipo_da_catalogo_data_scritta", ""),
        ("dpcm-1994-770/art-1", "risolta", "dec-1994-770/art-1", "tipo_da_catalogo_data_scritta", ""),
    ]


def test_dpcm_ripetuto_data_in_disambiguati_e_ai_ripetuti(tmp_path, monkeypatch):
    visto = {}
    vero = CR.risolvi_con_ripetuti

    def spia(storici, gruppi, data_di, solo_atti=None):
        visto["data_di"] = dict(data_di)
        visto["gruppi"] = gruppi
        return vero(storici, gruppi, data_di, solo_atti)

    monkeypatch.setattr(CR, "risolvi_con_ripetuti", spia)
    st = tmp_path / "storico"
    _storico(st, "PCM_DPC_2019_20G00006", "dpcm-2019-169", "20G00006", ["dpcm-2019-169/art-1"])
    _storico(st, "PCM_DPC_2019_20G00099", "dpcm-2019-169", "20G00099", ["dpcm-2019-169/art-1"])
    out = _esporta(
        tmp_path,
        [
            ("20G00006", "PCM_DPC", "2019", DPCM, "20191202", "169"),
            ("20G00099", "PCM_DPC", "2019", DPCM, "20191215", "169"),
        ],
    )
    dis = list(csv.DictReader(open(out.parent / "DISAMBIGUATI.tsv", encoding="utf-8"), delimiter="\t"))
    assert [(d["id"], d["data_atto"], d["data_atto_primo"], d["classe"]) for d in dis] == [
        ("dpcm-2019-169~20G00099", "20191215", "20191202", "data diversa")
    ]
    assert visto["data_di"].get("dpcm-2019-169") == "20191202"
    assert visto["data_di"].get("dpcm-2019-169~20G00099") == "20191215"
    assert [x["data"] for x in visto["gruppi"]["dpcm-2019-169"]] == ["2019-12-02", "2019-12-15"]


def test_nome_senza_trattino_nel_tipo_invariato(tmp_path):
    st = tmp_path / "storico"
    _storico(st, "PLE_1861_061U9203", "legge-1861-408", "061U9203", ["legge-1861-408/art-1"])
    _storico(st, "PLE_1861_061U9204", "legge-1861-408", "061U9204", ["legge-1861-408/art-1"])
    out = _esporta(
        tmp_path,
        [
            ("061U9203", "PLE", "1861", "LEGGE", "18610804", "408"),
            ("061U9204", "PLE", "1861", "LEGGE", "18610804", "408"),
        ],
    )
    dis = list(csv.DictReader(open(out.parent / "DISAMBIGUATI.tsv", encoding="utf-8"), delimiter="\t"))
    assert [(d["data_atto"], d["data_atto_primo"]) for d in dis] == [("18610804", "18610804")]
