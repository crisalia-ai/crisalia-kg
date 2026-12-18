"""Tests for `parser.costruisci`, `parser.rendi`, `parser.config` and other modules."""

import hashlib

import pytest

from parser import costruisci


def _doc(immagine, sha):
    fig = {
        "tipo": "figura",
        "num": "1",
        "figli": [],
        "didascalia": "SEGNALE DI RISCHIO BIOLOGICO",
        "file": None,
        "id": "x/all-45/fig-1",
    }
    return {
        "id": "x",
        "partizioni": [],
        "allegati": [{"tipo": "allegato", "num": "XLV", "figli": [fig], "id": "x/all-45"}],
        "_interno": {"provenienza": {"x/all-45/fig-1": {"immagine": str(immagine), "sha256": sha}}},
    }


def test_figura_copiata_con_il_nome_dell_id(tmp_path):
    img = tmp_path / "sorgente.png"
    img.write_bytes(b"PNG finto")
    doc = _doc(img, hashlib.sha256(img.read_bytes()).hexdigest())
    out = tmp_path / "pacchetto"
    out.mkdir()
    costruisci.figure(doc, out)
    fig = doc["allegati"][0]["figli"][0]
    assert fig["file"] == "figure/x_all-45_fig-1.png"
    assert (out / fig["file"]).read_bytes() == img.read_bytes()


def test_figura_con_sha256_diverso_si_ferma(tmp_path):
    img = tmp_path / "sorgente.png"
    img.write_bytes(b"PNG finto")
    out = tmp_path / "pacchetto"
    out.mkdir()
    with pytest.raises(ValueError):
        costruisci.figure(_doc(img, "0" * 64), out)
    assert not list((out / "figure").iterdir())


def test_due_figure_sullo_stesso_file_si_ferma(tmp_path):
    img = tmp_path / "sorgente.png"
    img.write_bytes(b"PNG finto")
    sha = hashlib.sha256(img.read_bytes()).hexdigest()
    out = tmp_path / "pacchetto"
    out.mkdir()
    usati = set()
    a, b = _doc(img, sha), _doc(img, sha)
    for d, i in ((a, "x/a_b/fig-1"), (b, "x/a/b_fig-1")):
        f = d["allegati"][0]["figli"][0]
        f["id"] = i
        d["_interno"]["provenienza"] = {i: {"immagine": str(img), "sha256": sha}}
    costruisci.figure(a, out, usati)
    with pytest.raises(ValueError):
        costruisci.figure(b, out, usati)


def test_figura_in_markdown():
    from parser.rendi import _Resa

    r = _Resa({})
    r.nodo(
        {
            "tipo": "figura",
            "num": "1",
            "figli": [],
            "id": "x/all-45/fig-1",
            "didascalia": "SEGNALE [A]",
            "file": "figure/x_all-45_fig-1.png",
        },
        0,
    )
    assert r.out[0] == r"![SEGNALE [A\]](figure/x_all-45_fig-1.png)"


def test_figura_senza_file_non_si_rende():
    from parser.rendi import _Resa

    with pytest.raises(ValueError):
        _Resa({}).nodo(
            {"tipo": "figura", "num": "1", "figli": [], "id": "x/all-45/fig-1", "didascalia": "S", "file": None}, 0
        )


def _pdf_tu():
    from parser.config import percorso
    from parser.lettori.pdf_allegati import cfg

    p = percorso("source_raw") / cfg()["atti"]["dlgs-2008-81"]["pdf"]
    if not p.exists():
        pytest.skip("PDF della fonte assente")
    return p


def test_contenuto_figura_xlv(tmp_path):
    from parser.lettori.pdf_allegati import contenuto_figura

    c = contenuto_figura("45", {"pagine": [471, 471], "edizione_atto": []}, _pdf_tu(), tmp_path, "dlgs-2008-81")
    figure = [e for e in c["elementi"] if e["tipo"] == "figura"]
    assert [f["dimensioni"] for f in figure] == [[108, 106]]
    assert [e for e in c["elementi"] if e["tipo"] == "testo"] == []
    assert c["entra"] and c["rubrica"] == "SEGNALE DI RISCHIO BIOLOGICO"
    assert (tmp_path / "figure" / figure[0]["file"]).exists()


def test_contenuto_figura_pagina_senza_immagini_non_entra(tmp_path):
    from parser.lettori.pdf_allegati import contenuto_figura

    c = contenuto_figura("46", {"pagine": [472, 472], "edizione_atto": []}, _pdf_tu(), tmp_path, "dlgs-2008-81")
    assert not c["entra"] and c["motivo"]


def test_testo_ruotato_letto_dal_basso():
    from types import SimpleNamespace

    from parser.lettori.pdf_allegati import _testo_ruotato

    ch = [
        {
            "text": c,
            "x0": 10.0,
            "x1": 18.0,
            "top": 100.0 - 8 * k,
            "bottom": 108.0 - 8 * k,
            "size": 8.0,
            "upright": False,
        }
        for k, c in enumerate("RISCHI")
    ]
    assert _testo_ruotato(SimpleNamespace(chars=ch), (0, 0, 50, 200)) == "RISCHI"
    ch[0]["upright"] = True
    assert _testo_ruotato(SimpleNamespace(chars=ch), (0, 0, 50, 200)) is None


def test_cartelli_del_493_con_la_didascalia(tmp_path):
    import pdfplumber
    import pypdfium2 as pdfium
    from PIL import Image

    from parser.config import percorso
    from parser.lettori.pdf_allegati import atti, figure_della_pagina

    f = percorso("source_raw") / atti()["dlgs-1996-493"]["pdf"]
    if not f.exists():
        pytest.skip("PDF della fonte assente")
    with pdfplumber.open(str(f)) as doc:
        tp = pdfium.PdfDocument(str(f))[6].get_textpage()
        el, disc, riq = figure_della_pagina(f, 7, doc.pages[6], tp, tmp_path, "dlgs-1996-493", "2", 50)
    assert len(el) == 14 and not disc
    assert [e["didascalia"] for e in el] == [
        "Vietato ai carrelli di movimentazione",
        "Non toccare",
        "Materiale infiammabile o alta temperatura",
        "Materiale esplosivo",
        "Sostanze velenose",
        "Sostanze corrosive",
        "Materiali radioattivi",
        "Carichi sospesi",
        "Carrelli di movimentazione",
        "Tensione elettrica pericolosa",
        "Pericolo generico",
        "Raggi laser",
        "Materiale comburente",
        "Radiazioni non ionizzanti",
    ]
    from PIL import ImageChops, ImageOps, ImageStat

    pg = pdfium.PdfDocument(str(f))[6]
    w, h = pg.get_size()
    pagina = pg.render(scale=2).to_pil().convert("L")
    imm = [o for o in pg.get_objects() if o.type == 3]
    for e in el:
        k = int(e["file"].rsplit("_", 1)[1].split(".")[0])
        l, b_, r, t_ = imm[k - 1].get_bounds()
        ritaglio = pagina.crop((int(l * 2), int((h - t_) * 2), int(r * 2), int((h - b_) * 2)))
        fig = ImageOps.fit(Image.open(tmp_path / "figure" / e["file"]).convert("L"), ritaglio.size)
        diff = lambda x: ImageStat.Stat(ImageChops.difference(x, ritaglio)).mean[0]
        assert diff(fig) < diff(ImageOps.flip(fig)), e["file"]
