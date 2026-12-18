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
<preamble><citations><citation><p>Visto il <ref href="/akn/it/act/legge/stato/1990-04-01/9/!main#art_2">articolo 2 della legge 1 aprile
1990, n. 9</ref>;</p></citation></citations></preamble>
<body>
<article eId="art_1"><num>Art. 1.</num><paragraph><content><p>((ARTICOLO ABROGATO DAL <ref href="/akn/it/act/decretoLegge/stato/2008-06-25/112/!main">D.L. 25 GIUGNO 2008, N. 112</ref>))</p></content></paragraph></article>
<article eId="art_2"><num>Art. 2.</num><paragraph><content><p>Come previsto dalla <ref href="/akn/it/act/legge/stato/1970-05-20/300/!main#art_18">legge 20 maggio 1970, n. 300</ref>.</p>
<p>------------</p><p>AGGIORNAMENTO (7)</p><p>Il <ref href="/akn/it/act/decretoLegislativo/stato/2010-12-13/212/!main">D.Lgs. 13 dicembre 2010, n. 212</ref>, ha confermato l'abrogazione</p></content></paragraph></article>
</body>
<attachments><attachment><doc name="Allegato-XV"><mainBody><p>il <ref href="/akn/it/act/decretoLegislativoLuogotenenziale/stato/1944-06-25/151/!main">decreto legislativo luogotenenziale 25 giugno 1944, n. 151</ref></p></mainBody></doc></attachment></attachments>
</act></akomaNtoso>""".encode("utf-8")
PROV = {
    "legge-2000-1/pre-1": {"elemento": "preamble"},
    "legge-2000-1/art-1": {"eId": "art_1"},
    "legge-2000-1/art-2": {"eId": "art_2"},
}


def test_origine_preambolo_e_motivo():
    refs, ins, err = S._ref_e_ins(XML, PROV, "legge-2000-1", "legge-2000-1")
    assert err is None
    vis = [(r[0], r[1].split("/stato/")[1].split("/!")[0], r[3], r[4]) for r in refs]
    assert vis == [
        ("legge-2000-1/pre-1", "1990-04-01/9", "preambolo", None),
        ("legge-2000-1/art-1", "2008-06-25/112", "avviso_abrogazione", None),
        ("legge-2000-1/art-2", "1970-05-20/300", "testo", None),
        ("legge-2000-1/art-2", "2010-12-13/212", "nota", None),
        ("legge-2000-1", "1944-06-25/151", "testo", "attachment_non_letto"),
    ]


def test_preambolo_senza_partizione_resta_sull_atto_col_motivo():
    refs, _, _ = S._ref_e_ins(XML, {k: v for k, v in PROV.items() if "pre-1" not in k}, "legge-2000-1", "legge-2000-1")
    assert (refs[0][0], refs[0][3], refs[0][4]) == ("legge-2000-1", "preambolo", "preambolo_non_letto")


def test_storico_ed_esportazione_con_origine(tmp_path):
    A = "legge-2000-1/art-2"
    ctx = _scrivi(tmp_path, [(None, "20261031", {A: _p("t")}, None)])
    p = Path(ctx["L"]) / "stor" / "V0.json.gz"
    with gzip.open(p, "rt", encoding="utf-8") as f:
        rec = json.load(f)
    rec["ref"] = [
        [A, "/akn/it/act/legge/stato/1970-05-20/300/!main", "legge 300", "testo", None],
        [A, "/akn/it/act/legge/stato/1970-05-20/300/!main", "LEGGE 300", "avviso_abrogazione", None],
        ["legge-2000-1", "/akn/it/act/legge/stato/1944-06-25/151/!main", "l. 151", "testo", "attachment_non_letto"],
    ]
    with gzip.open(p, "wt", encoding="utf-8") as f:
        json.dump(rec, f)
    st = S.storicizza_atto({}, ctx)
    assert sorted((c["partizione"], c["atto_citato"], c["origine"], c["motivo_da_atto"]) for c in st["citazioni"]) == [
        ("legge-2000-1", "legge-1944-151", "testo", "attachment_non_letto"),
        (A, "legge-1970-300", "avviso_abrogazione", None),
        (A, "legge-1970-300", "testo", None),
    ]
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(tmp_path / "storico"), out=str(out), src="", campione=""))
    cita = sorted(
        (r[":START_ID"], r[":END_ID"], r["origine"], r["motivo_da_atto"])
        for r in csv.DictReader(open(out / "archi_cita.csv", encoding="utf-8"))
    )
    assert cita == [
        ("legge-2000-1", "legge-1944-151", "testo", "attachment_non_letto"),
        (A, "legge-1970-300", "avviso_abrogazione", ""),
        (A, "legge-1970-300", "testo", ""),
    ]
