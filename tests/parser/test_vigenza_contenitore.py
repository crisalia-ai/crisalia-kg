"""Tests for `parser.lettori`."""

from parser.lettori import contenitore_abrogato_prevale


def test_contenitore_abrogato_prevale():
    vig = {"stato": "vigente", "data_testo": "2020-01-01", "abrogato_da": None}
    abr = {"stato": "abrogato", "data_testo": "2007-12-31", "abrogato_da": "y", "data_abrogazione": "2008-01-01"}
    doc = {
        "id": "x",
        "_interno": {"dubbi": []},
        "allegati": [],
        "partizioni": [
            {
                "id": "x/art-1",
                "tipo": "articolo",
                "vigenza": abr,
                "figli": [
                    {
                        "id": "x/art-1/co-1",
                        "tipo": "comma",
                        "vigenza": dict(vig, modifiche=["parte soppressa"]),
                        "figli": [{"id": "x/art-1/co-1/lett-a", "tipo": "lettera", "vigenza": vig, "figli": []}],
                    },
                    {"id": "x/art-1/co-2", "tipo": "comma", "figli": []},
                ],
            },
            {
                "id": "x/art-2",
                "tipo": "articolo",
                "vigenza": vig,
                "figli": [{"id": "x/art-2/co-1", "tipo": "comma", "vigenza": abr, "figli": []}],
            },
        ],
    }
    cambi = contenitore_abrogato_prevale(doc)
    assert [c["id"] for c in cambi] == ["x/art-1/co-1", "x/art-1/co-1/lett-a"]
    assert all(c["contenitore"] == "x/art-1" for c in cambi)
    a1 = doc["partizioni"][0]
    assert a1["figli"][0]["vigenza"] == abr and a1["figli"][0]["figli"][0]["vigenza"] == abr
    assert "vigenza" not in a1["figli"][1]
    assert doc["partizioni"][1]["figli"][0]["vigenza"] == abr and doc["partizioni"][1]["vigenza"] == vig
    assert len(doc["_interno"]["vigenza_dal_contenitore"]) == 2 and len(doc["_interno"]["dubbi"]) == 2


def test_atto_abrogato_come_contenitore():
    abr = {"stato": "abrogato", "data_testo": "2007-12-31", "abrogato_da": "y"}
    doc = {
        "id": "x",
        "vigenza": abr,
        "_interno": {"dubbi": []},
        "allegati": [],
        "partizioni": [
            {
                "id": "x/art-1",
                "tipo": "articolo",
                "vigenza": {"stato": "vigente", "data_testo": None, "abrogato_da": None},
                "figli": [],
            }
        ],
    }
    assert [c["contenitore"] for c in contenitore_abrogato_prevale(doc)] == ["x"]
    assert doc["partizioni"][0]["vigenza"] == abr
