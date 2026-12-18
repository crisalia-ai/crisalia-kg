"""Tests for `ricerca_normattiva.storicizza`."""

import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from test_derived_repeal_date import _p, _scrivi

from ricerca_normattiva import storicizza as S

A = "legge-2000-1/art-1"


def test_inizio_v0_non_plausibile_dalla_gazzetta(tmp_path):
    ctx = _scrivi(tmp_path, [(None, "20261031", {A: _p("t")}, None)])
    p = Path(ctx["L"]) / "stor" / "V0.json.gz"
    with gzip.open(p, "rt", encoding="utf-8") as f:
        rec = json.load(f)
    rec["data_espressione"] = "1040-07-17"
    with gzip.open(p, "wt", encoding="utf-8") as f:
        json.dump(rec, f)
    ctx["gu"] = "1940-07-02"
    iv = S.storicizza_atto({}, ctx)["partizioni"][A]["intervalli"]
    assert iv[0]["dal"] == "1940-07-02"
    ctx2 = dict(ctx, gu=None)
    st = S.storicizza_atto({}, ctx2)
    assert st["partizioni"][A]["intervalli"][0]["dal"] == "1040-07-17"
    assert st["versioni"][0]["dal"] == "1040-07-17"


def test_versione_futura_marcata(tmp_path):
    ctx = _scrivi(tmp_path, [(None, "20261231", {A: _p("t")}, None), ("20270101", "20261031", {A: _p("t2")}, None)])
    iv = S.storicizza_atto({}, ctx)["partizioni"][A]["intervalli"]
    assert iv[-1]["dal"] == "2027-01-01" and "futuro" in iv[-1]["flag"] and "futuro" not in iv[0]["flag"]
