"""Tests for `parser.punti_allegati`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from parser import punti_allegati as PA


def _par(t):
    return {"tipo": "paragrafo", "testo": t, "figli": []}


def test_allegato_tecnico_dichiarato_piatto():
    v = PA.piatti_per("dl-2003-269", "tecnico")
    assert len(v) == 1 and "8627" in v[0]["prova"] and "f586c76c" in v[0]["prova"]
    assert len(PA._cfg()["allegati_piatti"]) == 4


def test_indice_e_sezioni_restano_paragrafi():
    figli = [
        _par("SEZIONE A - DEFINIZIONI"),
        _par("SEZIONE C - OPERATIVITA' DELLA GARANZIA DELLO STATO"),
        _par("A. DEFINIZIONI"),
        _par("C. OPERATIVITA' DELLA GARANZIA DELLO STATO"),
        _par("testo"),
    ]
    allegato = {"tipo": "allegato", "num": "tecnico", "figli": [dict(f) for f in figli]}
    interno = {}
    assert PA.applica(allegato, "dl-2003-269", interno) is False
    assert [f["testo"] for f in allegato["figli"]] == [f["testo"] for f in figli]
