"""Tests for `parser.lettori`, `parser.lettori.formex`."""

import pytest

from parser.lettori import akn
from parser.lettori import pdf_allegati as pa


def test_riquadro_originale_ruotato_e_ritorno():
    w, h = 595.0, 842.0
    assert pa.riquadro_originale([h - 210, 100, h - 200, 110], 90, w, h) == [100, 200, 110, 210]
    assert pa.riquadro_originale([200, w - 110, 210, w - 100], -90, w, h) == [100, 200, 110, 210]
    with pytest.raises(ValueError):
        pa.riquadro_originale([0, 0, 1, 1], 180, w, h)


def test_dichiara_aree(tmp_path):
    f = tmp_path / "x.pdf"
    f.write_bytes(b"%PDF")
    a = {"pagina": 3, "riquadro": [1, 2, 3, 4], "tipo": "figure"}
    doc = {
        "_interno": {
            "provenienza": {
                "x/all-2/fig-1": {"pdf": str(f), "pagina": 3, "aree": [a]},
                "x/all-2/fig-2": {"pdf": str(f), "pagina": 3, "aree": [dict(a)]},
                "x/all-2/tab-1": {
                    "pdf": str(f),
                    "pagina": 4,
                    "aree": [
                        {"pagina": 4, "riquadro": [5, 6, 7, 8], "tipo": "tabella"},
                        {"pagina": 5, "riquadro": [5, 6, 7, 9], "tipo": "tabella"},
                    ],
                },
                "x/art-1": {"eId": "art_1"},
            }
        }
    }
    akn.dichiara_aree_pdf(doc)
    v = doc["_interno"]["aree_pdf"]
    assert [x["dove"] for x in v] == [["x/all-2/fig-1", "x/all-2/fig-2"], ["x/all-2/tab-1"], ["x/all-2/tab-1"]]
    assert v[0]["file"] == "x.pdf" and v[1]["pagina"] == 4 and v[2]["riquadro"] == [5, 6, 7, 9]


def test_righe_spezzate():
    class Pg:
        pass

    a, b, c, d = ({"text": x} for x in "abcd")
    pg = Pg()
    pg.chars = [a, b, {"text": "1"}, {"text": "2"}, {"text": "3"}, {"text": "4"}, c, d]
    assert pa.righe_spezzate(pg, [{"chars": [a, b, c, d]}]) == 1
    assert pa.righe_spezzate(pg, [{"chars": [a, b]}, {"chars": [c, d]}]) == 0


def test_tabelle_formex_dichiarate():
    doc = {
        "_interno": {
            "provenienza": {
                "x/all-37/tab-1": {"fonte": "dir", "file": "f.zip", "sha256_fonte": "ab", "tbl_formex": "0003"},
                "x/all-37/par-1": {"fonte": "dir", "file": "f.zip", "sha256_fonte": "ab"},
                "x/all-37/par-2": {
                    "fonte": "dir",
                    "file": "f.zip",
                    "sha256_fonte": "ab",
                    "formule_formex": {"allegato": 1, "formule": [4, 5]},
                },
            }
        }
    }
    akn.dichiara_formex(doc)
    assert [x["formula"] for x in doc["_interno"]["formule_formex"]] == [4, 5]
    assert doc["_interno"]["tabelle_formex"] == [
        {"dove": ["x/all-37/tab-1"], "file": "f.zip", "sha256": "ab", "tbl": "0003"}
    ]


def test_posizioni_delle_formule_del_formex():
    import xml.etree.ElementTree as ET

    from parser.lettori.formex import Formex

    ann = ET.fromstring(
        "<ANNEX><P>a<FORMULA>x</FORMULA><TBL><FORMULA>y</FORMULA></TBL></P><FORMULA>z</FORMULA></ANNEX>"
    )
    fx = Formex.__new__(Formex)
    fx._n_allegato = 2
    fx._formule = {id(f): k for k, f in enumerate(ann.iter("FORMULA"), 1)}
    assert fx._posizioni_formule(ann[0]) == {"formex_allegato": 2, "formex_formule": [1]}
    assert fx._posizioni_formule(ann[1]) == {"formex_allegato": 2, "formex_formule": [3]}
