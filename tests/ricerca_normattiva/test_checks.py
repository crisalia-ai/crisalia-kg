"""Tests for `ricerca_normattiva.checks`."""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))


def _K():
    from ricerca_normattiva import checks

    return checks


def _scrivi(d, nome, intest, righe):
    d.mkdir(parents=True, exist_ok=True)
    with open(d / (nome + ".csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(intest)
        w.writerows(righe)


def _grafo(d, modifiche, cita, lettura=True, aid="legge-2000-1", altro=False):
    col = ["id:ID", ":LABEL", "codice", "letto:boolean", "id_canonico"] + (["lettura"] if lettura else [])
    r = [
        [aid, "Atto", "000U0001", "true", aid.split("~")[0]] + (["letta"] if lettura else []),
        ["legge-1990-7", "Atto", "", "false", "legge-1990-7"] + (["non_letto"] if lettura else []),
    ]
    if altro:
        r.append(["dpr-2000-1", "Atto", "000U0001", "true", "dpr-2000-1"] + (["letta"] if lettura else []))
    _scrivi(d, "nodi_atto", col, r)
    _scrivi(
        d,
        "archi_modifica",
        [":START_ID", ":END_ID", ":TYPE"],
        [[aid, "legge-1990-7", "MODIFICA"]] * modifiche
        + ([["dpr-2000-1", "legge-1990-7", "MODIFICA"]] * 2 if altro else []),
    )
    _scrivi(d, "archi_cita", [":START_ID", ":END_ID", ":TYPE"], [[aid + "/art-1", "legge-1990-7", "CITA"]] * cita)


def test_elenco_dei_30():
    K = _K()
    ids = [k[0] for k in K.K]
    assert ["K%02d" % i for i in range(1, 31)] == [x for x in ids if x != "K17b"]
    assert all(k[1] in (K.B, K.A, K.M, K.T) and k[3] for k in K.K)


def test_classi(tmp_path):
    K = _K()
    _grafo(tmp_path / "v1", 1, 1, lettura=False)
    _grafo(tmp_path / "v2", 1, 3)
    assert (
        K.main(
            ["classi", "--v1", str(tmp_path / "v1"), "--v2", str(tmp_path / "v2"), "--out", str(tmp_path / "a.json")]
        )
        == 0
    )
    r = json.load(open(tmp_path / "a.json"))
    assert r["totali"]["CITA"] == {"v1": 1, "v2": 3} and r["ok"]
    _grafo(tmp_path / "v3", 2, 1)
    assert (
        K.main(
            ["classi", "--v1", str(tmp_path / "v1"), "--v2", str(tmp_path / "v3"), "--out", str(tmp_path / "b.json")]
        )
        == 1
    )
    assert json.load(open(tmp_path / "b.json"))["rossi_invarianti"][0]["classe"] == "MODIFICA"


def test_classi_per_codice(tmp_path):
    K = _K()
    _grafo(tmp_path / "v1", 1, 1, lettura=False, aid="legge-2000-1~000U0001", altro=True)
    _grafo(tmp_path / "v2", 1, 1)
    assert (
        K.main(
            ["classi", "--v1", str(tmp_path / "v1"), "--v2", str(tmp_path / "v2"), "--out", str(tmp_path / "c.json")]
        )
        == 0
    )
    assert json.load(open(tmp_path / "c.json"))["totali"]["MODIFICA"] == {"v1": 1, "v2": 1}
