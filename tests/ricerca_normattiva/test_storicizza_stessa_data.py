"""Tests for `ricerca_normattiva.storicizza`."""

import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ricerca_normattiva import storicizza as S

FINE = "20261031"
T_COMMA_3 = (
    "Il ricorso dev'essere presentato alla cancelleria della Corte di Cassazione, che ne rilascia ricevuta, entro il "
    "termine di trenta giorni dall'entrata in vigore del presente decreto e dev'essere sottoscritto da un avvocato "
    "ammesso al patrocinio innanzi alla stessa Corte, munito di mandato speciale nelle forme stabilite dall'art. 136, "
    "comma 3, del Codice di procedura penale."
)
T_COMMA_2 = T_COMMA_3.replace("comma 3, del Codice", "comma 2, del Codice")


def _atto(tmp_path, atto, codice, versioni, vigenza_atto=None):
    L = tmp_path / "lavoro" / codice
    (L / "stor").mkdir(parents=True)
    (L / "akn").mkdir()
    ver = []
    for j, (ini, R, parts) in enumerate(versioni):
        ver.append({"V": j, "inizio": ini, "R": R})
        rec = {
            "j": j,
            "V": j,
            "inizio": S.iso(ini),
            "R": S.iso(R),
            "partizioni": parts,
            "vigenza_atto": vigenza_atto if j == len(versioni) - 1 else None,
            "ref": [],
            "ins": {},
        }
        with gzip.open(L / "stor" / ("V%d.json.gz" % j), "wt", encoding="utf-8") as f:
            json.dump(rec, f)
    (L / "akn" / ("%s_%s.xml" % (codice, versioni[-1][1]))).write_bytes(b"<akomaNtoso/>")
    return {"L": str(L), "D": str(tmp_path), "id": atto, "id_canonico": atto, "codice": codice, "ver": ver}


def _forma(ivs):
    return [(x["dal"], x["al"], x["stato"], x["flag"], x["versioni"]) for x in ivs]


def _sovrapposti(st, pid):
    return [a for a in st["anomalie"] if a.get("partizione") == pid and a["regola"] == "intervallo"]


def test_tipo_modificato_dlcps_1947_494_art3_co1(tmp_path):
    pid, padre = "dlcps-1947-494/art-3/co-1", "dlcps-1947-494/art-3"
    ab = {"stato": "abrogato", "data_abrogazione": "2009-12-16", "abrogato_da": "dl-2008-200", "ereditata_da": padre}
    c = lambda t, v=None: ["comma", "1", None, None, t, None, v, padre]
    ctx = _atto(
        tmp_path,
        "dlcps-1947-494",
        "047U0494",
        [
            ("19470709", "19470708", {pid: c(T_COMMA_3)}),
            ("19470709", "19530308", {pid: c(T_COMMA_2)}),
            ("19530309", "20091215", {pid: c(T_COMMA_2)}),
            ("20091216", FINE, {pid: c(T_COMMA_2, ab)}),
        ],
    )
    st = S.storicizza_atto({}, ctx)
    iv = st["partizioni"][pid]["intervalli"]
    assert _forma(iv) == [
        ("1947-07-09", "2009-12-15", "vigente", ["modificato", "stessa_data_di_inizio"], [1, 2]),
        ("2009-12-16", None, "abrogato", ["abrogato_ereditato"], [3]),
    ]
    assert iv[0]["testo"] == [None, T_COMMA_2, None]
    assert iv[0]["sostituite_stesso_giorno"] == [
        {"versioni": [0], "impronta": "2d7677eb3856c144", "stato": "vigente", "flag": []}
    ]
    assert "sostituite_stesso_giorno" not in iv[1]
    assert _sovrapposti(st, pid) == []


def test_tipo_abrogato_dllgt_1918_972_art1(tmp_path):
    pid = "dllgt-1918-972/art-1"
    vig = {"stato": "vigente", "data_testo": "1918-07-22", "abrogato_da": None}
    ab = {
        "stato": "abrogato",
        "data_testo": "1918-07-22",
        "abrogato_da": "dl-1925-209",
        "data_abrogazione": "1918-07-22",
    }
    a = lambda v: ["articolo", "1", "Art. 1.", None, None, None, v, "dllgt-1918-972"]
    vig_atto = {
        "stato": "abrogato",
        "data_testo": "1918-07-21",
        "abrogato_da": "dl-1925-209",
        "data_abrogazione": "1918-07-22",
        "articolo_abrogante": None,
    }
    ctx = _atto(
        tmp_path,
        "dllgt-1918-972",
        "018U0972",
        [
            ("19180722", "19180721", {pid: a(vig)}),
            ("19180722", "20091215", {pid: a(ab)}),
            ("20091216", FINE, {pid: a(ab)}),
        ],
        vigenza_atto=vig_atto,
    )
    st = S.storicizza_atto({}, ctx)
    iv = st["partizioni"][pid]["intervalli"]
    assert _forma(iv) == [("1918-07-22", None, "abrogato", ["abrogato", "stessa_data_di_inizio"], [1, 2])]
    assert [(s["versioni"], s["stato"], s["flag"]) for s in iv[0]["sostituite_stesso_giorno"]] == [([0], "vigente", [])]
    assert _sovrapposti(st, pid) == []


def test_tre_versioni_lo_stesso_giorno_e_inserito(tmp_path):
    pid, padre = "legge-2000-1/art-2", "legge-2000-1"
    p = lambda t: ["articolo", "2", "Art. 2.", None, t, None, None, padre]
    q = ["articolo", "1", "Art. 1.", None, "uno", None, None, padre]
    ctx = _atto(
        tmp_path,
        "legge-2000-1",
        "000U0001",
        [
            ("20000105", "20010228", {"legge-2000-1/art-1": q}),
            ("20010301", "20010228", {"legge-2000-1/art-1": q, pid: p("a")}),
            ("20010301", "20010228", {"legge-2000-1/art-1": q, pid: p("b")}),
            ("20010301", FINE, {"legge-2000-1/art-1": q, pid: p("c")}),
        ],
    )
    st = S.storicizza_atto({}, ctx)
    iv = st["partizioni"][pid]["intervalli"]
    assert _forma(iv) == [("2001-03-01", None, "vigente", ["inserito", "modificato", "stessa_data_di_inizio"], [3])]
    assert iv[0]["testo"] == [None, "c", None]
    assert [(s["versioni"], s["flag"]) for s in iv[0]["sostituite_stesso_giorno"]] == [
        ([1], ["inserito"]),
        ([2], ["inserito", "modificato", "stessa_data_di_inizio"]),
    ]
    assert _forma(st["partizioni"]["legge-2000-1/art-1"]["intervalli"]) == [
        ("2000-01-05", None, "vigente", [], [0, 1, 2, 3])
    ]


def test_giorni_diversi_invariati(tmp_path):
    pid = "legge-2000-1/art-1"
    p = lambda t: ["articolo", "1", "Art. 1.", None, t, None, None, "legge-2000-1"]
    ctx = _atto(
        tmp_path,
        "legge-2000-1",
        "000U0001",
        [("20000105", "20050630", {pid: p("t1")}), ("20050701", FINE, {pid: p("t2")})],
    )
    iv = S.storicizza_atto({}, ctx)["partizioni"][pid]["intervalli"]
    assert _forma(iv) == [
        ("2000-01-05", "2005-06-30", "vigente", [], [0]),
        ("2005-07-01", None, "vigente", ["modificato"], [1]),
    ]
    assert all("sostituite_stesso_giorno" not in x for x in iv)
