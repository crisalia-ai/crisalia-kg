"""Tests for `ricerca_normattiva.grafo_esporta`, `ricerca_normattiva.storicizza`."""

import argparse
import csv
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from test_derived_repeal_date import _p, _scrivi

from ricerca_normattiva import grafo_esporta as GE
from ricerca_normattiva import storicizza as S

XML = """<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act><meta/>
<body><article eId="art_1"><num>Art. 1.</num><paragraph><content><p>E' approvato il regolamento allegato.</p></content></paragraph></article></body>
<attachments>
<attachment><doc name="Regolamento-art. 1"><mainBody><p>Ai sensi della <ref href="/akn/it/act/legge/stato/1990-08-07/241/!main">legge 7 agosto 1990, n. 241</ref>,
<ins eId="ins_1">parole inserite</ins>.</p></mainBody></doc></attachment>
<attachment><doc name="Regolamento - art. 2"><mainBody><p>------------</p><p>AGGIORNAMENTO (1)</p><p>Il <ref href="/akn/it/act/decretoLegislativo/stato/2010-12-13/212/!main">D.Lgs. 212/2010</ref></p></mainBody></doc></attachment>
<attachment><doc name="Allegato 1"><mainBody><p>vedi <ref href="/akn/it/act/legge/stato/1970-05-20/300/!main">legge 300</ref></p></mainBody></doc></attachment>
<attachment><doc name="Quadri generali"><mainBody><p>la <ref href="/akn/it/act/legge/stato/1978-08-05/468/!main">legge 468</ref></p></mainBody></doc></attachment>
</attachments></act></akomaNtoso>""".encode("utf-8")
PROV = {"dec-2006-244/art-1": {"eId": "art_1"}, "dec-2006-244/all-1": {"nome": "Allegato 1"}}
NL = ["Regolamento-art. 1", "Regolamento - art. 2"]
AN = "dec-2006-244/annesso-regolamento"


def test_sezione_e_id_del_testo_annesso():
    assert S.sezione_annesso("Regolamento-art. 5") == "Regolamento"
    assert S.sezione_annesso("Regolamento  -  art. 6 bis") == "Regolamento"
    assert S.sezione_annesso("Quadri generali") == "Quadri generali"
    assert (
        S.id_annesso("x", "Convenzione - art. 3") == S.id_annesso("x", "Convenzione-art. 1") == "x/annesso-convenzione"
    )
    assert S.id_annesso("x", "Statuto dell'Universita'-art. 2") == "x/annesso-statuto-dell-universita"


def test_nomi_degli_attachment_non_letti_dallo_scartato():
    inter = {
        "_interno": {
            "scartato": [
                {
                    "dove": "dec-2006-244/attachment «Regolamento-art. 1»",
                    "testo": "t",
                    "motivo": "attachment_non_letto",
                    "dettaglio": "d",
                },
                {
                    "dove": "dec-2006-244/attachment «Regolamento-art. 1»",
                    "testo": "t",
                    "motivo": "attachment_non_letto",
                    "dettaglio": "d",
                },
                {"dove": "dec-2006-244/art-1", "testo": "t", "motivo": "apparato_normattiva", "dettaglio": "d"},
            ]
        }
    }
    assert S.attachment_non_letti(inter) == ["Regolamento-art. 1"]
    assert S.attachment_non_letti({}) == []


def test_citazioni_e_inserimenti_dentro_l_allegato_non_letto():
    refs, ins, err = S._ref_e_ins(XML, PROV, "dec-2006-244", "dec-2006-244", NL)
    assert err is None
    vis = [(r[0], r[1].split("/stato/")[1].split("/!")[0], r[3], r[4], r[5] if len(r) > 5 else "-") for r in refs]
    assert vis == [
        (AN, "1990-08-07/241", "parte_non_letta", "attachment_non_letto", "testo"),
        (AN, "2010-12-13/212", "parte_non_letta", "attachment_non_letto", "nota"),
        ("dec-2006-244/all-1", "1970-05-20/300", "testo", None, "-"),
        ("dec-2006-244", "1978-08-05/468", "testo", "attachment_non_letto", "-"),
    ]
    assert ins == {"ins_1": [AN, "parole inserite"]}
    refs0, ins0, _ = S._ref_e_ins(XML, PROV, "dec-2006-244", "dec-2006-244")
    assert (
        refs0[0][0] == "dec-2006-244"
        and refs0[0][3:] == ("testo", "attachment_non_letto")
        and ins0["ins_1"][0] == "dec-2006-244"
    )


def test_nodo_allegato_e_archi_nell_esportazione(tmp_path):
    A = "legge-2000-1/art-1"
    AN2 = "legge-2000-1/annesso-regolamento"
    ctx = _scrivi(tmp_path, [(None, "20261031", {A: _p("t")}, None)])
    p = Path(ctx["L"]) / "stor" / "V0.json.gz"
    with gzip.open(p, "rt", encoding="utf-8") as f:
        rec = json.load(f)
    rec["attachment_non_letti"] = ["Regolamento-art. 1", "Regolamento - art. 2"]
    rec["ref"] = [
        [A, "/akn/it/act/legge/stato/1970-05-20/300/!main", "legge 300", "testo", None],
        [
            AN2,
            "/akn/it/act/legge/stato/1990-08-07/241/!main",
            "l. 241",
            "parte_non_letta",
            "attachment_non_letto",
            "testo",
        ],
        [
            AN2,
            "/akn/it/act/legge/stato/1990-08-07/241/!main",
            "L. 241",
            "parte_non_letta",
            "attachment_non_letto",
            "nota",
        ],
    ]
    with gzip.open(p, "wt", encoding="utf-8") as f:
        json.dump(rec, f)
    st = S.storicizza_atto({}, ctx)
    vecchi = ("sezione", "attachment", "dal", "al", "n_versioni")
    assert {k: {c: v[c] for c in vecchi} for k, v in st["allegati_non_letti"].items()} == {
        AN2: {
            "sezione": "Regolamento",
            "attachment": ["Regolamento-art. 1", "Regolamento - art. 2"],
            "dal": st["versioni"][0]["dal"],
            "al": None,
            "n_versioni": 1,
        }
    }
    assert sorted((c["partizione"], c["origine"], c.get("origine_testo")) for c in st["citazioni"]) == [
        (AN2, "parte_non_letta", "nota"),
        (AN2, "parte_non_letta", "testo"),
        (A, "testo", None),
    ]
    sp = sorted((tmp_path / "storico").glob("*.json.gz"))[0]
    with gzip.open(sp, "rt", encoding="utf-8") as f:
        s_ = json.load(f)
    s_["novelle"] = [
        {
            "partizione": AN2,
            "dal": "2010-01-01",
            "atti_modificanti": ["legge-2009-5"],
            "metodo_atti": "stessa_data",
            "tipo": {"textualMod": "insertion", "disposto": None},
            "testo": "inserite",
        }
    ]
    with gzip.open(sp, "wt", encoding="utf-8") as f:
        json.dump(s_, f)
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(tmp_path / "storico"), out=str(out), src="", campione=""))
    al = list(csv.DictReader(open(out / "nodi_allegato.csv", encoding="utf-8")))
    assert [(r["id:ID"], r[":LABEL"], r["atto"], r["sezione"], r["letto:boolean"]) for r in al] == [
        (AN2, "Allegato", "legge-2000-1", "Regolamento", "false")
    ]
    ha = [
        (r[":START_ID"], r[":END_ID"], r[":TYPE"])
        for r in csv.DictReader(open(out / "archi_ha_allegato.csv", encoding="utf-8"))
    ]
    assert ha == [("legge-2000-1", AN2, "HA_ALLEGATO")]
    cita = sorted(
        (r[":START_ID"], r[":END_ID"], r["origine"], r["motivo_da_atto"], r["origine_testo"])
        for r in csv.DictReader(open(out / "archi_cita.csv", encoding="utf-8"))
    )
    assert cita == [
        (AN2, "legge-1990-241", "parte_non_letta", "attachment_non_letto", "nota"),
        (AN2, "legge-1990-241", "parte_non_letta", "attachment_non_letto", "testo"),
        (A, "legge-1970-300", "testo", "", ""),
    ]
    nov = [(r[":START_ID"], r[":END_ID"]) for r in csv.DictReader(open(out / "archi_novella.csv", encoding="utf-8"))]
    assert nov == [("legge-2009-5", AN2)]
    man = json.load(open(out / "MANIFEST.json"))["conteggi"]
    assert (man["Allegato"], man["HA_ALLEGATO"], man["CITA_da_allegato"], man["NOVELLA_verso_allegato"]) == (1, 1, 2, 1)
    assert "NOVELLA_destinazione_assente" not in man
