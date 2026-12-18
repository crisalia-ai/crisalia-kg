"""Tests for `ricerca_normattiva.reading`, `ricerca_normattiva.reading_report`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ricerca_normattiva import reading as P


def _righe():
    r = []
    for t, d, n in (("A", 1900, 1000), ("A", 1910, 3000), ("B", 1900, 1), ("C", 1950, 2), ("C", 1960, 7)):
        r += [{"codice": "%s%d%d" % (t, d, i), "cartella": "x", "tipo": t, "decennio": str(d)} for i in range(n)]
    return r


def test_assegna_somma_e_minimi():
    N = {"a": 1000, "b": 3000, "c": 1, "d": 2, "e": 7}
    q = P.assegna(N, 50)
    assert sum(q.values()) == 50
    assert q["c"] == 1 and q["d"] == 2 and q["e"] >= 2
    assert q["b"] > q["a"] > q["e"]
    assert all(q[h] <= N[h] for h in N)
    assert P.assegna({"a": 3, "b": 4}, 100) == {"a": 3, "b": 4}


def test_campione_riproducibile_e_pesi():
    a = P.estrai_campione(_righe(), 60, 7)
    assert [x["codice"] for x in a] == [x["codice"] for x in P.estrai_campione(_righe(), 60, 7)]
    assert [x["codice"] for x in a] != [x["codice"] for x in P.estrai_campione(_righe(), 60, 8)]
    assert len(a) == 60 and len({x["codice"] for x in a}) == 60
    assert abs(sum(x["peso"] for x in a) - len(_righe())) < 1e-9


def test_versioni_dai_nomi():
    nomi = [
        "c/1947-01-04_047U0001_VIGENZA_1949-02-20_V2.xml",
        "c/1947-01-04_047U0001_ORIGINALE_V0.xml",
        "c/1947-01-04_047U0001_VIGENZA_1948-12-21_V1.xml",
    ]
    v, sc = P.versioni_dai_nomi(nomi, "1947-01-04", "20261031")
    assert [x["V"] for x in v] == [0, 1, 2] and not sc
    assert [x["R"] for x in v] == ["19481220", "19490219", "20261031"]
    assert [x["inizio"] for x in v] == [None, "19481221", "19490220"]
    v, sc = P.versioni_dai_nomi(
        ["c/a_X_ORIGINALE_V0.xml", "c/a_X_VIGENZA_2000-01-01_V1.xml", "c/a_X_VIGENZA_2000-01-01_V2.xml"],
        "1990-01-01",
        "20261031",
    )
    assert [x["V"] for x in v] == [0, 2] and len(sc) == 1


def test_id_atto():
    assert P.id_atto("rd", "1942", "262", "19420316") == "rd-1942-262"
    assert P.id_atto("legge", "1861", "408 ter", "18610804") == "legge-1861-08-04"
    assert P.id_atto("dl", "2000", "", "20000102") == "dl-2000-01-02"
    assert P.id_atto("dlgs", "2008", "81", "20080409", {"dlgs-2008-81"}) == "dlgs-2008-04-09"


def test_chiave_atto_distingue_lo_stesso_codice():
    assert P.chiave_atto({"tipo": "PLE", "anno": "1862", "codice": "062U0420"}) != P.chiave_atto(
        {"tipo": "PPR", "anno": "1962", "codice": "062U0420"}
    )


def test_conta_grafo():
    g = P.conta_grafo([{"p1": "a", "p2": "b"}, {"p1": "a", "p2": "c", "p3": "d"}, {"p1": "e", "p3": "d"}])
    assert g["partizioni"] == 3 and g["versioni_grafo"] == 5 and g["eventi"] == 3
    assert g["nodi"] == 1 + 3 + 5 + 3
    assert g["archi"] == 3 + 5 + 5 + 2 + 3


def test_nodi_del_doc():
    d = {
        "partizioni": [{"id": "x/art-1", "testo": "t", "figli": [{"id": "x/art-1/co-1", "testo": "u"}]}],
        "allegati": [{"id": "x/all-1", "rubrica": "r"}],
    }
    n = P.nodi_del_doc(d)
    assert set(n) == {"x/art-1", "x/art-1/co-1", "x/all-1"} and n["x/art-1"] != n["x/art-1/co-1"]


def test_decodifica():
    import base64

    assert P.decodifica(b"<?xml a") == b"<?xml a"
    assert P.decodifica(base64.b64encode(b"<?xml a")) == b"<?xml a"


def test_analisi_totale_stratificato_e_classi():
    from ricerca_normattiva import reading_report as A

    r = [
        {"strato": "a", "N_strato": 10, "y": 1},
        {"strato": "a", "N_strato": 10, "y": 0},
        {"strato": "b", "N_strato": 2, "y": 1},
        {"strato": "b", "N_strato": 2, "y": 1},
    ]
    t, se, lo, hi = A.ic_strato(r, lambda x: x["y"])
    assert t == 7 and se > 0 and lo < t < hi
    assert A.classe_perdite(["all:Convenzione - art. 1: «x» (9 caratteri)"]).startswith("attachment per articolo")
    assert A.classe_perdite(["all:Tabelle: «x»", 'bloccante: {"motivo": "attachment_non_letto"}']).startswith(
        "attachment non letto"
    )
    assert A.classe_perdite(["body, art_1: «x» (1 caratteri)"]).startswith("testo perso nel corpo")
    co = A.ols([[1.0, x] for x in (1.0, 2.0, 3.0)], [3.0, 5.0, 7.0])
    assert abs(co[0] - 1) < 1e-9 and abs(co[1] - 2) < 1e-9


def test_riunisci_versione_mancante_e_rossa():
    import time

    ctx = {"ver": [{"V": 0, "R": "19500101"}, {"V": 1, "R": "20261031"}], "rc_d1": 0, "t_atto": time.time()}
    e0 = {"V": 0, "R": "19500101", "verde": True, "secondi": 1.0, "bytes_uscita": 10}
    r = P.riunisci_atto({"versioni": []}, ctx, [(e0, {"x/art-1": "a"}), None])
    assert (
        not r["verde"]
        and r["versioni"][1]["errore"] == "versione mancante nella riunione"
        and r["versioni"][1]["V"] == 1
    )
    r = P.riunisci_atto(
        {"versioni": []}, ctx, [(e0, {"x/art-1": "a"}), (dict(e0, V=1, R="20261031"), {"x/art-1": "a"})]
    )
    assert r["verde"] and r["verde_ultima"] and r["grafo"]["versioni_grafo"] == 1 and r["bytes_uscita"] == 20
    r = P.riunisci_atto({"versioni": []}, dict(ctx, rc_d1=1), [(e0, None), (dict(e0, V=1), None)])
    assert not r["verde"]


def test_alias_riservati_ripete_le_correzioni_con_l_id_con_la_data(tmp_path):
    import yaml

    t = "\n".join(
        [
            "atti:",
            "- id: dlgs-2008-81",
            "  estremi: {tipo: dlgs, numero: 81}",
            "- id: legge-1990-1",
            "punti_allegati:",
            "  titolo_massimo: 150",
            "  correzioni:",
            "    - atto: dlgs-2008-81",
            '      allegato: "4"',
            "      tipo: numero",
            "    - atto: altro-2000-1",
            '      allegato: "1"',
            "correzioni_dalla_gazzetta:",
            "  - atto: dlgs-2008-81",
            '    allegato: "21"',
            "alias_atti: {}",
            "fine: 1",
            "",
        ]
    )
    fr = tmp_path / "frame.tsv"
    fr.write_text(
        "codice\ttipo\tanno\tdecennio\tdenominazione\tdata_atto\tnumero\tgu\tcartella\tn_versioni\tbytes_xml\tzip\n"
        "008G0104\tPLL\t2008\t2000\tDECRETO LEGISLATIVO\t20080409\t81\t2008-04-30\tx\t65\t1\tz\n"
        "090U0002\tPLE\t1990\t1990\tLEGGE\t19900105\t2\t1990-01-06\tx\t1\t1\tz\n",
        encoding="utf-8",
    )
    y = yaml.safe_load(P.alias_riservati(t, str(fr)))
    co = y["punti_allegati"]["correzioni"]
    assert [c["atto"] for c in co] == ["dlgs-2008-81", "altro-2000-1"] and co[0]["tipo"] == "numero"
    assert [c["atto"] for c in y["correzioni_dalla_gazzetta"]] == ["dlgs-2008-81"]
    assert y["alias_atti"] == {"dlgs-2008-04-09": "dlgs-2008-81"}
    assert y["fine"] == 1 and y["punti_allegati"]["titolo_massimo"] == 150
