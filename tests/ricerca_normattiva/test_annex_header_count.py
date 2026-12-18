"""Tests for `parser.vigenza`, `parser.normattiva`, `ricerca_normattiva.conta_allegati_intestazione`."""

import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from parser import vigenza
from parser.normattiva import DatoMancante


class _Fonte:
    def akn(self, atto_id, vig=None):
        raise DatoMancante(atto_id)


def _ab(data, da):
    return {"stato": "abrogato", "data_testo": None, "abrogato_da": da, "data_abrogazione": data}


def _doc(*figli_all):
    art = {
        "id": "x/art-1",
        "tipo": "articolo",
        "num": "1",
        "figli": [],
        "testo": "((PROVVEDIMENTO ABROGATO))",
        "vigenza": _ab(None, "rd-1905-227"),
    }
    al = {
        "id": "x/all-senza-numero-1",
        "tipo": "allegato",
        "num": "senza-numero-1",
        "figli": list(figli_all),
        "vigenza": {"stato": "vigente", "data_testo": "1905-06-21", "abrogato_da": None},
    }
    return {
        "id": "x",
        "estremi": {"tipo": "rd", "numero": 507, "anno": 1901, "data": "1901-05-05", "titolo": "T"},
        "partizioni": [art],
        "allegati": [al],
        "_interno": {"dubbi": []},
    }


def _par(n, t, vig=None):
    d = {"id": "x/all-senza-numero-1/par-%d" % n, "tipo": "paragrafo", "num": str(n), "figli": [], "testo": t}
    if vig:
        d["vigenza"] = vig
    return d


def test_traccia_solo_quando_la_regola_decide():
    d = _doc(_par(1, "Modelli"), _par(2, "MODELLO B", _ab("1905-06-21", "rd-1905-227")))
    assert vigenza.stato_atto(d, _Fonte())["stato"] == "abrogato"
    assert d["_interno"]["allegati_solo_intestazione"] == ["x/all-senza-numero-1"]
    d2 = _doc(_par(1, "Testo vero dell'allegato"), _par(2, "MODELLO B", _ab("1905-06-21", "rd-1905-227")))
    assert vigenza.stato_atto(d2, _Fonte()) is None and "allegati_solo_intestazione" not in d2["_interno"]


def test_conteggio_sugli_storici(tmp_path):
    from ricerca_normattiva import conta_allegati_intestazione as C

    for i, al in enumerate([["x/all-1"], [], None]):
        r = {"data_abrogazione_ricavata": "2010-12-16", "regola_data_ricavata": "parser_prima_versione_abrogata"}
        if al is not None:
            r["allegati_solo_intestazione"] = al
        with gzip.open(tmp_path / ("A%d.json.gz" % i), "wt", encoding="utf-8") as f:
            json.dump({"atto": "a-%d" % i, "vigenza_ricavata": r}, f)
    es = C.conta(str(tmp_path))
    assert es["atti_cambiati_dalla_regola_1b_allegato"] == 1 and es["esempi"][0]["atto"] == "a-0"
