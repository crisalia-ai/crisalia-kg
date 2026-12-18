"""Tests for `ricerca_normattiva.storicizza`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from test_derived_repeal_date import _p, _scrivi

from ricerca_normattiva import storicizza as S

A, B, C = "legge-2000-1/art-1", "legge-2000-1/art-2", "legge-2000-1/art-3"


def _zero_giorni(st):
    return [
        (pid, iv["dal"])
        for pid, P in st["partizioni"].items()
        for iv in P["intervalli"]
        if iv["al"] is not None
        and iv["al"] == iv["dal"]
        and "solo_in_versione_sostituita_stesso_giorno" not in iv["flag"]
    ]


def test_sparita_lo_stesso_giorno_con_intervalli_prima(tmp_path):
    ctx = _scrivi(
        tmp_path,
        [
            (None, "20091231", {A: _p("a"), B: _p("b")}, None),
            ("20100101", "20100101", {A: _p("a"), B: _p("b2")}, None),
            ("20100101", "20261031", {A: _p("a")}, None),
        ],
    )
    st = S.storicizza_atto({}, ctx)
    ivb = st["partizioni"][B]["intervalli"]
    assert [(x["dal"], x["al"]) for x in ivb] == [("2000-01-05", "2009-12-31")]
    assert ivb[0]["sostituite_stesso_giorno"][0]["versioni"] == [1]
    assert _zero_giorni(st) == []


def test_sparita_lo_stesso_giorno_senza_intervalli_prima_resta_marcata(tmp_path):
    ctx = _scrivi(
        tmp_path,
        [
            (None, "20091231", {A: _p("a")}, None),
            ("20100101", "20100101", {A: _p("a"), C: _p("c")}, None),
            ("20100101", "20261031", {A: _p("a")}, None),
        ],
    )
    st = S.storicizza_atto({}, ctx)
    ivc = st["partizioni"][C]["intervalli"]
    assert len(ivc) == 1 and ivc[0]["dal"] == ivc[0]["al"] == "2010-01-01"
    assert "solo_in_versione_sostituita_stesso_giorno" in ivc[0]["flag"]
    assert _zero_giorni(st) == []
