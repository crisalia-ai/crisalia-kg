"""Tests for `ricerca_normattiva.storicizza`."""

import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ricerca_normattiva import storicizza as S


def test_id_canonico_e_href():
    assert S.id_canonico("dlgs", "20080409", "81") == "dlgs-2008-81"
    assert S.id_canonico("legge", "1861-08-04", "408 ter") == "legge-1861-08-04"
    assert S.atto_da_href("/akn/it/act/decretoLegislativo/stato/2008-04-09/81/!main#art_2-com1") == (
        "dlgs-2008-81",
        "art_2-com1",
    )
    assert S.atto_da_href("/akn/it/act/DECRETO-LEGGE/stato/1979-05-26/154/!main") == ("dl-1979-154", "")
    assert (
        S.atto_da_href("/akn/it/act/DECRETO_DEL_PRESIDENTE_DELLA_REPUBBLICA/stato/1965-06-30/1124/!main")[0]
        == "dpr-1965-1124"
    )
    assert S.atto_da_href("urn:nir:stato:legge:1973-08-07;519#4") == ("legge-1973-519", "4")
    assert S.atto_da_href("urn:nir:stato:regio.decreto:1934-07-27;1265#Testo unico-art. 194")[0] == "rd-1934-1265"
    assert S.atto_da_href("http://eur-lex.europa.eu/x") is None
    assert S.atto_da_href("/akn/it/act/codice.civile/stato/1942-03-16/262/!main#art_2087") == (
        "rd-1942-262",
        "art_2087",
    )
    assert S.atto_da_href("/akn/it/act/decretoLegislativo/stato/2008/81/!main#art_2") == ("dlgs-2008-81", "art_2")
    assert S.atto_da_href("/akn/it/act/direttivaUe/eu/1992/57/!main") == ("dir-1992-57", "")
    assert S.atto_da_href("/akn/it/act/legge/stato/2008/12bis/!main") is None
    assert S.atto_da_href("/akn/it/act/tipoInventato/stato/2000-01-01/1/!main") is None


def test_riferimento_dal_frammento():
    assert S.rf_da_frammento("x", "art_2-com5-let_a") == {"ref_id": "x", "articolo": "2", "comma": "5", "lettera": "a"}
    assert S.rf_da_frammento("x", "art_1") == {"ref_id": "x", "articolo": "1"}
    assert S.rf_da_frammento("x", "") == {"ref_id": "x"}
    assert S.rf_da_frammento("x", "all_2") == {"ref_id": "x", "allegato": "2"}


def _p(testo, vig=None, padre="legge-2000-1"):
    return ["comma", "1", "1.", None, testo, None, vig, padre]


def _scrivi(tmp_path, versioni, vigenza_atto=None, xml_ultima=b"<akomaNtoso/>"):
    L = tmp_path / "lavoro" / "PLE_2000_000U0001"
    (L / "stor").mkdir(parents=True)
    (L / "akn").mkdir()
    (L / "registro.yaml").write_text(
        json.dumps({"atti": [{"estremi": {"tipo": "legge", "data": "2000-01-01", "numero": "1"}}]})
    )
    ver = []
    for j, (ini, R, parts) in enumerate(versioni):
        ver.append({"V": j, "inizio": ini, "R": R})
        rec = {
            "j": j,
            "V": j,
            "inizio": S.iso(ini),
            "R": S.iso(R),
            "data_espressione": "2000-01-05",
            "partizioni": parts,
            "vigenza_atto": vigenza_atto if j == len(versioni) - 1 else None,
            "ref": [],
            "ins": {},
        }
        with gzip.open(L / "stor" / ("V%d.json.gz" % j), "wt", encoding="utf-8") as f:
            json.dump(rec, f)
    (L / "akn" / ("000U0001_%s.xml" % versioni[-1][1])).write_bytes(xml_ultima)
    return {"L": str(L), "D": str(tmp_path), "id": "legge-2000-1", "codice": "000U0001", "ver": ver}


def test_intervalli_modifica_e_d1(tmp_path):
    a = "legge-2000-1/art-1/co-1"
    ab = {"stato": "abrogato", "data_abrogazione": "2010-03-01", "abrogato_da": "dl-2010-5", "data_testo": "2010-02-28"}
    ctx = _scrivi(
        tmp_path,
        [
            (None, "20050630", {a: _p("t1")}),
            ("20050701", "20100228", {a: _p("t2")}),
            ("20100301", "20261031", {a: _p("t2", ab)}),
        ],
    )
    res = {}
    st = S.storicizza_atto(res, ctx)
    assert st["atto"] == "legge-2000-1"
    iv = st["partizioni"]["legge-2000-1/art-1/co-1"]["intervalli"]
    assert [(x["dal"], x["al"], x["stato"]) for x in iv] == [
        ("2000-01-05", "2005-06-30", "vigente"),
        ("2005-07-01", "2010-02-28", "vigente"),
        ("2010-03-01", None, "abrogato"),
    ]
    assert iv[1]["flag"] == ["modificato"] and iv[2]["flag"] == ["abrogato"]
    assert iv[2]["testo"] == iv[1]["testo"]
    assert st["verde"] and res["storico"]["intervalli"] == 3 and res["storico"]["grafo"]["archi"]["SEGUE"] == 2
    assert (tmp_path / "storico" / "PLE_2000_000U0001.json.gz").exists()


def test_d1_testo_diverso_e_anomalia(tmp_path):
    a = "legge-2000-1/art-1"
    ab = {"stato": "abrogato", "data_abrogazione": "2010-03-01", "abrogato_da": "dl-2010-5"}
    ctx = _scrivi(tmp_path, [(None, "20100228", {a: _p("vero")}), ("20100301", "20261031", {a: _p("altro", ab)})])
    st = S.storicizza_atto({}, ctx)
    assert not st["verde"] and st["anomalie"][0]["regola"] == "D1"


def test_inserita_sparita_e_d3(tmp_path):
    a, b = "legge-2000-1/art-1", "legge-2000-1/art-2"
    ab_atto = {"stato": "abrogato", "data_abrogazione": "2020-01-01", "abrogato_da": "dlgs-2019-9"}
    ctx = _scrivi(
        tmp_path,
        [
            (None, "20091231", {a: _p("a")}),
            ("20100101", "20151231", {a: _p("a"), b: _p("b")}),
            ("20160101", "20261031", {b: _p("b")}),
        ],
        vigenza_atto=ab_atto,
    )
    st = S.storicizza_atto({}, ctx)
    pa, pb = st["partizioni"]["legge-2000-1/art-1"]["intervalli"], st["partizioni"]["legge-2000-1/art-2"]["intervalli"]
    assert [(x["dal"], x["al"]) for x in pa] == [("2000-01-05", "2015-12-31")] and pa[0]["flag_fine"] == ["sparita"]
    assert pb[0]["flag"] == ["inserito"] and pb[0]["dal"] == "2010-01-01"
    assert [(x["dal"], x["al"], x["stato"]) for x in pb] == [
        ("2010-01-01", "2019-12-31", "vigente"),
        ("2020-01-01", None, "abrogato"),
    ]
    assert pb[1]["flag"] == ["abrogato_con_l_atto_D3"]
    assert [x["stato"] for x in st["intervalli_atto"]] == ["vigente", "abrogato"] and st["intervalli_atto"][0][
        "al"
    ] == "2019-12-31"


def test_versione_senza_uscita_e_rossa(tmp_path):
    a = "legge-2000-1/art-1"
    ctx = _scrivi(tmp_path, [(None, "20091231", {a: _p("a")}), ("20100101", "20261031", {a: _p("a")})])
    (Path(ctx["L"]) / "stor" / "V1.json.gz").unlink()
    st = S.storicizza_atto({}, ctx)
    assert not st["verde"] and st["rossi"]


XML = b"""<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act><meta>
<lifecycle source=""><eventRef date="2000-01-05" eId="e0" source="ro1"/><eventRef date="2010-03-01" eId="e1" source="rp1"/></lifecycle>
<analysis source=""><passiveModifications><textualMod eId="pmod_0" type="insertion"><source href="#"/><destination href="#ins_1"/>
<new><text>((COMMA ABROGATO DAL D.L. 5/2010))</text></new></textualMod></passiveModifications>
<activeModifications><textualMod eId="amod_0" type="insertion"><source href="urn:nir:stato:legge:2000-01-01;1#3"/>
<destination href="urn:nir:stato:legge:1973-08-07;519#4"/><new><text>ha disposto (con l'art. 3, comma 1) la modifica dell'art. 4.</text></new>
</textualMod></activeModifications></analysis>
<references source=""><original eId="ro1" href="/akn/it/act/LEGGE/stato/2000-01-01/1/!main"/>
<passiveRef eId="rp1" href="/akn/it/act/DECRETO-LEGGE/stato/2010-02-20/5/!main"/></references></meta></act></akomaNtoso>"""


def test_metadati_akn_e_novelle(tmp_path):
    ev, mods = S.metadati_akn(XML)
    assert [(e["data"], e["atto"], e["originale"]) for e in ev] == [
        ("2000-01-05", "legge-2000-1", True),
        ("2010-03-01", "dl-2010-5", False),
    ]
    assert mods["passive"][0]["tipo"] == "insertion" and mods["passive"][0]["destination"] == "#ins_1"
    assert S.tipo_novella(mods["active"][0]["testo"], "insertion") == {
        "textualMod": "insertion",
        "disposto": "la modifica",
    }
    a = "legge-2000-1/art-1/co-1"
    ab = {"stato": "abrogato", "data_abrogazione": "2010-03-01", "abrogato_da": "dl-2010-5"}
    ctx = _scrivi(
        tmp_path, [(None, "20100228", {a: _p("t")}), ("20100301", "20261031", {a: _p("t", ab)})], xml_ultima=XML
    )
    p = Path(ctx["L"]) / "stor" / "V1.json.gz"
    with gzip.open(p, "rt", encoding="utf-8") as f:
        rec = json.load(f)
    rec["ins"] = {"ins_1": ["legge-2000-1/art-1/co-1", "((COMMA ABROGATO DAL D.L. 5/2010))"]}
    with gzip.open(p, "wt", encoding="utf-8") as f:
        json.dump(rec, f)
    st = S.storicizza_atto({}, ctx)
    nv = st["novelle"][0]
    assert (
        nv["partizione"] == "legge-2000-1/art-1/co-1"
        and nv["dal"] == "2010-03-01"
        and nv["atti_modificanti"] == ["dl-2010-5"]
    )
    assert nv["metodo_atti"] == "stessa_data"
    m = st["modifiche_attive"][0]
    assert (
        m["atto_modificato"] == "legge-1973-519"
        and m["da"] == "legge-2000-1"
        and m["tipo"]["disposto"] == "la modifica"
    )


def test_risolvi_citazioni():
    s1 = {
        "atto": "legge-2000-1",
        "partizioni": {"legge-2000-1/art-1": {}, "legge-2000-1/art-1/co-2": {}},
        "citazioni": [
            {
                "partizione": "legge-2000-1/art-1",
                "atto_citato": "legge-2000-1",
                "frammento": "art_1-com2",
                "forme": ["comma 2"],
                "dal": "2000-01-05",
                "al": None,
            },
            {
                "partizione": "legge-2000-1/art-1",
                "atto_citato": "dlgs-2008-81",
                "frammento": "art_2",
                "forme": [],
                "dal": "2000-01-05",
                "al": None,
            },
        ],
    }
    occ, stati = S.risolvi([s1])
    assert occ[0][1] == "legge-2000-1/art-1/co-2" and occ[0][3] == "risolta"
    assert occ[1][3] == "fuori_pacchetto" and stati["risolta"] == 1


def test_sottopartizioni_ereditano_l_abrogazione():
    ab = {"stato": "abrogato", "data_abrogazione": "2010-03-01", "abrogato_da": "dl-2010-5", "data_testo": "2010-02-28"}
    doc = {
        "id": "legge-2000-01-01",
        "partizioni": [
            {
                "id": "legge-2000-01-01/art-1",
                "tipo": "articolo",
                "vigenza": ab,
                "figli": [{"id": "legge-2000-01-01/art-1/co-1", "tipo": "comma", "testo": "t", "figli": []}],
            },
            {"id": "legge-2000-01-01/art-2", "tipo": "articolo", "figli": []},
        ],
        "allegati": [],
    }
    p = S._partizioni(doc, "legge-2000-1")
    assert set(p) == {"legge-2000-1/art-1", "legge-2000-1/art-1/co-1", "legge-2000-1/art-2"}
    v = p["legge-2000-1/art-1/co-1"][6]
    assert (
        v["stato"] == "abrogato" and v["data_abrogazione"] == "2010-03-01" and v["ereditata_da"] == "legge-2000-1/art-1"
    )
    assert p["legge-2000-1/art-2"][6] is None and p["legge-2000-1/art-1/co-1"][7] == "legge-2000-1/art-1"
