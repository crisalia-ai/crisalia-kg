"""Tests for `parser.punti_allegati`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from parser import punti_allegati as PA


def _par(t):
    return {"tipo": "paragrafo", "testo": t, "figli": []}


def test_allegato_1_dichiarato_piatto():
    v = PA.piatti_per("dl-2003-269", "1")
    assert len(v) == 1 and v[0]["motivo"] and "f586c76c" in v[0]["prova"]
    assert PA.piatti_per("dl-2003-269", "2") == []


def test_due_elenchi_nella_stessa_sezione_restano_paragrafi():
    figli = [
        _par("D. Documentazione"),
        _par("a) dichiarazione del richiedente"),
        _par("b) perizia giurata"),
        _par("La domanda deve essere integrata dalla:"),
        _par("a) denuncia in catasto"),
        _par("b) denuncia ICI"),
    ]
    allegato = {"tipo": "allegato", "num": "1", "figli": [dict(f) for f in figli]}
    interno = {}
    assert PA.applica(allegato, "dl-2003-269", interno) is False
    assert [f["testo"] for f in allegato["figli"]] == [f["testo"] for f in figli]
    assert interno["punti_allegati"]["piatti"][0]["allegato"] == "1"
