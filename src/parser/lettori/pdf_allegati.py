"""Reads from the PDF the annexes that the AKN gives only as images: tables, cell text, paragraphs."""

from __future__ import annotations

import argparse
import functools
import json
import logging
import re
import subprocess
import sys
import unicodedata
from collections import Counter
from pathlib import Path

from parser.config import RADICE, carica, percorso
from parser.lettori import allegati_controllo

log = logging.getLogger("parser.pdf_allegati")


@functools.lru_cache(maxsize=1)
def _simboli() -> tuple:
    return tuple(cfg()["simboli"].items())


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFC", s or "").replace(" ", " ")
    for a, b in _simboli():
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip()


def bordi_orizzontali(pg) -> list[dict]:
    c = cfg()["bordi_laterali"]
    tol = c["tolleranza"]
    vert = [r for r in pg.rects if r["width"] <= c["spessore_filetto"] and r["height"] > c["spessore_filetto"]]
    quote = {}
    for r in vert:
        for y in (r["top"], r["bottom"]):
            q = next((k for k in quote if abs(k - y) <= tol), y)
            quote.setdefault(q, []).append(r)
    oriz = [(e["top"], e["x0"], e["x1"]) for e in pg.horizontal_edges if e["x1"] - e["x0"] > 2 * tol]
    if vert:
        vx0, vx1 = min(r["x0"] for r in vert), max(r["x1"] for r in vert)
        if sum(1 for oy, ox0, ox1 in oriz if min(ox1, vx1) - max(ox0, vx0) > (vx1 - vx0) / 4) > 1:
            return []
    colonne = []
    for x in sorted(round(r["x0"], 1) for r in vert):
        if not colonne or x - colonne[-1] > tol:
            colonne.append(x)
    out = []
    for y, rs in quote.items():
        rotti = set()
        for r in rs:
            cx = [x for x in colonne if abs(x - round(r["x0"], 1)) <= tol]
            if not cx:
                raise ValueError("bordi impliciti: separatore a x=%.1f senza colonna" % r["x0"])
            rotti.add(cx[0])
        if len(rotti) < c["righe"]:
            continue
        for xa, xb in zip(colonne, colonne[1:]):
            taglia = any(
                xa <= (ch["x0"] + ch["x1"]) / 2 <= xb and ch["top"] < y - 0.5 and ch["bottom"] > y + 0.5
                for ch in pg.chars
                if ch["text"].strip()
            )
            if xa in rotti and xb in rotti and not taglia:
                out.append(
                    {
                        "object_type": "line",
                        "x0": xa,
                        "x1": xb + c["spessore_filetto"],
                        "top": y,
                        "bottom": y,
                        "width": xb + c["spessore_filetto"] - xa,
                        "height": 0,
                    }
                )
    return out


def bordi_laterali(pg) -> list[dict]:
    c = cfg()["bordi_laterali"]
    tol = c["tolleranza"]
    nero = lambda v: v is not None and all(float(x) == 0 for x in (v if isinstance(v, (list, tuple)) else [v]))
    per_y = {}
    for r in pg.rects:
        if r["height"] <= c["spessore_filetto"] and nero(r.get("non_stroking_color")):
            per_y.setdefault(round(r["top"]), []).append((r["x0"], r["x1"]))
    filetti = []
    for y, seg in sorted(per_y.items()):
        seg.sort()
        a, b = seg[0]
        for x0, x1 in seg[1:]:
            if x0 <= b + tol:
                b = max(b, x1)
            else:
                filetti.append((y, a, b))
                a, b = x0, x1
        filetti.append((y, a, b))
    gruppi = []
    for y, a, b in filetti:
        if b - a < c["larghezza_minima"]:
            continue
        g = next((g for g in gruppi if abs(g["a"] - a) <= tol and abs(g["b"] - b) <= tol), None)
        if g is None:
            gruppi.append({"a": a, "b": b, "f": [(y, a, b)]})
        else:
            g["a"], g["b"] = min(g["a"], a), max(g["b"], b)
            g["f"].append((y, a, b))
    verticali = [
        r
        for r in pg.rects
        if r["width"] <= c["spessore_filetto"]
        and r["height"] > c["spessore_filetto"]
        and nero(r.get("non_stroking_color"))
    ]

    def separati(g, y0, y1):
        return not any(
            g["a"] - tol <= v["x0"] <= g["b"] + tol and v["top"] <= y0 + tol and v["bottom"] >= y1 - tol
            for v in verticali
        )

    tabelle = []
    for g in gruppi:
        fs = sorted(g["f"])
        pezzo = [fs[0]]
        for f0, f1 in zip(fs, fs[1:]):
            if separati(g, f0[0], f1[0]):
                tabelle.append(pezzo)
                pezzo = []
            pezzo.append(f1)
        tabelle.append(pezzo)
    out = []
    for fs in tabelle:
        if len(fs) >= c["righe"]:
            alto, basso = min(f[0] for f in fs), max(f[0] for f in fs) + c["spessore_filetto"]
            out += [
                {
                    "object_type": "line",
                    "x0": x,
                    "x1": x,
                    "top": alto,
                    "bottom": basso,
                    "width": 0,
                    "height": basso - alto,
                }
                for x in (min(f[1] for f in fs), max(f[2] for f in fs))
            ]
    return out


def cfg():
    return carica()["allegati_grafici"]


def atti() -> dict:
    return cfg()["atti"]


def pdf_atto(atto: str) -> Path:
    import hashlib

    ac = atti()[atto]
    f = percorso("source_raw") / ac["pdf"]
    if "sha256" in ac and hashlib.sha256(f.read_bytes()).hexdigest() != ac["sha256"]:
        raise ValueError("%s: il PDF %s non ha lo sha256 della configurazione" % (atto, f))
    return f


def _ruotata(pg) -> int:
    import pypdfium2.raw as pdfium_c

    conta = {0: 0, 90: 0, -90: 0}
    for o in pg.get_objects():
        if o.type == pdfium_c.FPDF_PAGEOBJ_TEXT:
            a, b, c, d, e, f = o.get_matrix().get()
            conta[0 if abs(b) < 1e-3 else (90 if b > 0 else -90)] += 1
    return max(conta, key=conta.get)


def raddrizza(pdf: Path, pagine: list, dest: Path, extra: tuple, contenuto_dritto: bool = False) -> tuple[Path, list]:
    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_c

    src = pdfium.PdfDocument(str(pdf))
    new = pdfium.PdfDocument.new()
    new.import_pages(src, [n - 1 for n in pagine])
    pat = [re.compile(p) for p in list(cfg()["edizione"]) + list(extra)]
    registro = []
    for k, n in enumerate(pagine):
        pg = new[k]
        rot = _ruotata(pg)
        if not rot:
            registro.append({"pagina": n, "rotazione": 0, "tolto": [], "dritto": []})
            continue
        w, h = pg.get_size()
        tp = pg.get_textpage()
        m = pdfium.PdfMatrix(0, -1, 1, 0, 0, w) if rot == 90 else pdfium.PdfMatrix(0, 1, -1, 0, h, 0)
        tolto = []
        for o in pg.get_objects(max_depth=5):
            if o.type == pdfium_c.FPDF_PAGEOBJ_TEXT and abs(o.get_matrix().get()[1]) < 1e-3:
                l, b_, r_, t_ = o.get_bounds()
                tolto.append((-t_, -b_, l, norm(tp.get_text_bounded(l, b_, r_, t_))))
        for o in [o for o in pg.get_objects(max_depth=5) if o.level == 0]:
            o.transform(m)
        testo = [x for x in sorted(tolto) if x[3]]
        dritto = [r for r in _righe_tolte(testo) if not any(p.search(r) for p in pat)]
        if dritto and not contenuto_dritto:
            raise ValueError(
                "pagina %d: testo dritto su una pagina ruotata che non è dell'edizione: %s" % (n, _righe_tolte(testo))
            )
        pg.set_mediabox(0, 0, h, w)
        pg.gen_content()
        registro.append(
            {
                "pagina": n,
                "rotazione": rot,
                "tolto": [r for r in _righe_tolte(testo) if r not in dritto],
                "dritto": dritto,
            }
        )
    f = dest / "raddrizzate" / ("%s_p%d-%d.pdf" % (pdf.stem, pagine[0], pagine[-1]))
    f.parent.mkdir(parents=True, exist_ok=True)
    new.save(str(f))
    return f, registro


def _righe_tolte(pezzi: list[tuple]) -> list[str]:
    righe = []
    for alto, basso, x, s in sorted(pezzi):
        if righe and alto < righe[-1][1] and basso > righe[-1][0]:
            righe[-1][2].append((x, s))
            righe[-1][1] = max(righe[-1][1], basso)
        else:
            righe.append([alto, basso, [(x, s)]])
    return [norm(" ".join(s for _, s in sorted(r[2]))) for r in righe]


def righe_spezzate(pg, linee: list) -> int:
    idx = {id(c): i for i, c in enumerate(pg.chars)}
    n = 0
    for ln in linee:
        ii = sorted(idx[id(c)] for c in ln["chars"])
        if any(b - a > cfg()["righe_spezzate_salto"] for a, b in zip(ii, ii[1:])):
            n += 1
    return n


def riquadro_originale(r: list, rot: int, w: float, h: float) -> list:
    x0, t0, x1, b1 = r
    if rot == 90:
        out = [t0, h - x1, b1, h - x0]
    elif rot == -90:
        out = [w - b1, x0, w - t0, x1]
    else:
        raise ValueError("rotazione %r" % rot)
    return [round(v, 2) for v in out]


def _ripagina(c: dict, pagine: list) -> dict:
    for chiave in ("elementi", "tabelle_discordi", "testo_discorde", "edizione_tolta"):
        for e in c[chiave]:
            e["pagina"] = pagine[e["pagina"] - 1]
    c["pagine_ordine_geometrico"] = [pagine[p - 1] for p in c["pagine_ordine_geometrico"]]
    c["pagine"] = [pagine[0], pagine[-1]]
    return c


def cartella() -> Path:
    p = Path(cfg()["cartella_lavoro"])
    return p if p.is_absolute() else RADICE / p


def tabelle_pdfplumber(pdf, pagine):
    import pdfplumber

    out = {}
    with pdfplumber.open(str(pdf)) as doc:
        for n in pagine:
            pg = doc.pages[n - 1]
            ts = pg.find_tables({"vertical_strategy": "lines", "horizontal_strategy": "lines"})
            out[n] = [{"bbox": list(t.bbox), "celle": [[norm(c) for c in r] for r in t.extract()]} for t in ts]
    return out


def tabelle_docling(pdf, pagine, ocr: bool):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
    from docling.document_converter import DocumentConverter, PdfFormatOption

    op = PdfPipelineOptions()
    op.do_ocr = ocr
    op.do_table_structure = True
    op.table_structure_options.mode = TableFormerMode.ACCURATE
    op.table_structure_options.do_cell_matching = not ocr
    conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=op)})
    res = conv.convert(str(pdf), page_range=(min(pagine), max(pagine)))
    out = {n: [] for n in pagine}
    for t in res.document.tables:
        pag = t.prov[0].page_no if t.prov else None
        if pag not in out:
            continue
        g = t.data.grid
        celle = []
        for r, riga in enumerate(g):
            celle.append(
                [
                    norm(c.text) if (c.start_row_offset_idx, c.start_col_offset_idx) == (r, k) else ""
                    for k, c in enumerate(riga)
                ]
            )
        out[pag].append({"celle": celle})
    return out


def confronta(a: list[list[str]], b: list[list[str]]) -> list[dict]:
    if len(a) != len(b) or any(len(x) != len(y) for x, y in zip(a, b)):
        return [{"forma": [len(a), max((len(r) for r in a), default=0), len(b), max((len(r) for r in b), default=0)]}]
    return [
        {"riga": i, "colonna": j, "A": x, "B": y}
        for i, (ra, rb) in enumerate(zip(a, b))
        for j, (x, y) in enumerate(zip(ra, rb))
        if norm(x) != norm(y)
    ]


def parole_pdfplumber(pdf, n, riquadri):
    import pdfplumber

    with pdfplumber.open(str(pdf)) as doc:
        pg = doc.pages[n - 1]
        fuori = pg.filter(
            lambda o: (
                not any(
                    r[0] - 1 <= o.get("x0", 0) <= r[2] + 1 and r[1] - 1 <= o.get("top", 0) <= r[3] + 1 for r in riquadri
                )
            )
        )
        righe = fuori.extract_text(layout=False).splitlines()
        corpi = [(round(c["size"], 1), c["text"], c["top"]) for c in fuori.chars]
    return [norm(r) for r in righe if norm(r)], corpi


def parole_pdfium(pdf, n, riquadri):
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf))
    pg = doc[n - 1]
    h = pg.get_height()
    tp = pg.get_textpage()
    pezzi = []
    for i in range(tp.count_chars()):
        c = tp.get_text_range(i, 1)
        if not c:
            continue
        if c.strip():
            l, b, r, tt = tp.get_charbox(i)
            x, y = (l + r) / 2, h - (b + tt) / 2
            if any(q[0] - 1 <= x <= q[2] + 1 and q[1] - 1 <= y <= q[3] + 1 for q in riquadri):
                continue
        pezzi.append(c)
    righe = "".join(pezzi).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return [norm(r) for r in righe if norm(r)]


def togli_edizione(
    righe: list[str],
    richiami: set[str],
    note: bool = False,
    apici: set[str] | None = None,
    piccole: set[int] | None = None,
    extra: tuple = (),
) -> tuple[list[str], list[str]]:
    pat = [re.compile(p) for p in list(cfg()["edizione"]) + list(extra)]
    if note:
        return _togli_edizione_note(righe, richiami, pat, apici or set(), piccole or set())
    tenute, tolte, in_nota, in_richiami = [], [], False, False
    for r in righe:
        if any(p.search(r) for p in pat):
            tolte.append(r)
            in_richiami = in_richiami or bool(re.match(r"^Richiami all", r))
            continue
        m = re.match(r"^(\d{1,3})\s+\S", r)
        if in_nota or (m and m.group(1) in richiami) or (r.strip() in richiami):
            in_nota = True
            tolte.append(r)
            continue
        if in_richiami and re.match(r"^-\s*Art\.", r):
            tolte.append(r)
            continue
        in_richiami = False
        tenute.append(r)
    return tenute, tolte


def _togli_edizione_note(righe, richiami, pat, apici, piccole):
    rx_mod = re.compile(cfg()["note_edizione"])
    sezioni = [re.compile(x) for x in cfg()["edizione_sezioni"]]
    tenute, tolte, nota, in_note, in_richiami = [], [], [], False, False
    corrente, dopo_testata, in_sezione = None, False, False

    def chiudi():
        if nota:
            (tolte if rx_mod.search(" ".join(nota)) else tenute).extend(nota)
            nota.clear()

    for k, r in enumerate(righe):
        if in_sezione or any(s.search(r) for s in sezioni):
            chiudi()
            in_sezione = True
            tolte.append(r)
            continue
        if any(p.search(r) for p in pat):
            chiudi()
            tolte.append(r)
            in_richiami = in_richiami or bool(re.match(r"^Richiami all", r))
            dopo_testata = bool(re.match(r"^ALLEGATO\s", r))
            continue
        if dopo_testata:
            dopo_testata = False
            if r == r.upper() and re.search(r"[A-ZÀ-Ý]{3}", r) and not re.match(r"^\d", r):
                tolte.append(r)
                continue
        if in_richiami and re.match(r"^-\s*Art\.", r):
            tolte.append(r)
            continue
        in_richiami = False
        m = re.match(r"^(\d{1,3})\s+\S", r)
        if (
            (m and m.group(1) in richiami)
            or r.strip() in richiami
            or (in_note and m and corrente is not None and int(m.group(1)) == corrente + 1)
            or (m and m.group(1) in apici and k in piccole and rx_mod.search(r))
        ):
            chiudi()
            in_note = True
            corrente = int(m.group(1)) if m else int(r.strip())
            nota.append(r)
            continue
        if in_note:
            nota.append(r)
            continue
        tenute.append(r)
    chiudi()
    return tenute, tolte


def _senza_frammenti(s: str | None) -> str:
    righe = (s or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(r for r in righe if not re.fullmatch(r"[gjpqy(),\s]{1,8}", r))


def apici_qualsiasi(corpi) -> set[str]:
    out, corrente, prec = set(), "", None
    for size, ch, top in corpi:
        if (
            ch.isdigit()
            and prec is not None
            and size < prec[0] - 1.5
            and abs(top - prec[2]) < 6
            and top <= prec[2] + 0.5
        ):
            corrente += ch
            continue
        if corrente:
            out.add(corrente)
            corrente = ""
        prec = (size, ch, top)
    if corrente:
        out.add(corrente)
    return out


def richiami_in_apice(corpi) -> set[str]:
    out, corrente, prec = set(), "", None
    for size, ch, top in corpi:
        if (
            ch.isdigit()
            and prec is not None
            and size < prec[0] - 1.5
            and abs(top - prec[2]) < 6
            and top <= prec[2] + 0.5
            and (corrente or prec[1].isupper())
        ):
            corrente += ch
            continue
        if corrente:
            out.add(corrente)
            corrente = ""
        prec = (size, ch, top)
    if corrente:
        out.add(corrente)
    return out


def estrai(num: str, spec: dict, pdf: Path) -> dict:
    if spec.get("tipo") == "immagine":
        raise ValueError("allegato %s: pagine immagine, da leggere con python -m parser.lettori.allegati_ocr" % num)
    pagine = list(range(spec["pagine"][0], spec["pagine"][1] + 1))
    tb = tabelle_pdfplumber(pdf, pagine)
    ta = tabelle_docling(pdf, pagine, ocr=False)
    tabelle, discordanze, paragrafi, tolte, testo_disc = [], [], [], [], []
    for n in pagine:
        a, b = ta.get(n) or [], tb.get(n) or []
        if len(a) != len(b):
            discordanze.append({"pagina": n, "tabelle": [len(a), len(b)]})
        for k, (x, y) in enumerate(zip(a, b)):
            d = confronta(x["celle"], y["celle"])
            if d:
                discordanze.append({"pagina": n, "tabella": k + 1, "celle": d})
            tabelle.append(
                {
                    "pagina": n,
                    "celle": y["celle"] if not d else None,
                    "concorde": not d,
                    "A": x["celle"],
                    "B": y["celle"],
                }
            )
        riq = [t["bbox"] for t in b]
        ra, corpi = parole_pdfplumber(pdf, n, riq)
        rb = parole_pdfium(pdf, n, riq)
        richiami = richiami_in_apice(corpi)
        ta_, tolte_a = togli_edizione(ra, richiami)
        tb_, _ = togli_edizione(rb, richiami)
        if re.sub(r"\s+", "", "".join(ta_)) != re.sub(r"\s+", "", "".join(tb_)):
            testo_disc.append({"pagina": n, "A": ta_, "B": tb_})
        paragrafi.append({"pagina": n, "righe": ta_})
        tolte.append({"pagina": n, "righe": tolte_a, "richiami_in_apice": sorted(richiami)})
    return {
        "allegato": num,
        "pdf": str(pdf),
        "pagine": spec["pagine"],
        "tipo": spec.get("tipo", "testo"),
        "tabelle": tabelle,
        "paragrafi": paragrafi,
        "discordanze_tabelle": discordanze,
        "discordanze_testo": testo_disc,
        "edizione_tolta": tolte,
        "letture": {"A": "docling TableFormer", "B": "pdfplumber (linee)"},
        "letture_testo": {"A": "pdfplumber (pdfminer)", "B": "pypdfium2 (PDFium)"},
    }


def unisci_righe(s: str | None) -> str:
    s = (s or "").replace("\r\n", "\n").replace("\r", "\n").replace("\x02", "-")
    s = re.sub(r"-[ \t]*\n[ \t]*", "-", s)
    return norm(s)


def _confrontabile(s: str | None) -> str:
    return re.sub(r"\s+", "", (s or "").replace("\x02", "-").replace("\ufffe", "-").replace("’", "'"))


def _testo_ruotato(pg, cella) -> str | None:
    x0, top, x1, bottom = cella
    ch = [
        c
        for c in pg.chars
        if x0 <= (c["x0"] + c["x1"]) / 2 <= x1 and top <= (c["top"] + c["bottom"]) / 2 <= bottom and c["text"].strip()
    ]
    if not ch or any(c["upright"] for c in ch):
        return None
    colonne = []
    for c in sorted(ch, key=lambda c: c["x0"]):
        if colonne and abs(colonne[-1][0] - c["x0"]) <= 2:
            colonne[-1][1].append(c)
        else:
            colonne.append((c["x0"], [c]))
    righe = []
    for _, cs in colonne:
        cs.sort(key=lambda c: -c["top"])
        r, prec = "", None
        for c in cs:
            if prec is not None and prec["top"] - c["bottom"] > c["size"] / 3:
                r += " "
            r += c["text"]
            prec = c
        righe.append(r)
    return "\n".join(righe)


def bitmap_come_nella_pagina(o):
    from PIL import ImageOps

    a, b, c, d, e, f = o.get_matrix().get()
    if abs(b) > 1e-6 or abs(c) > 1e-6:
        raise ValueError(
            "immagine ruotata o inclinata nella pagina (matrice %s): da trattare a parte" % ((a, b, c, d),)
        )
    img = o.get_bitmap(render=False).to_pil()
    verso = []
    if d < 0:
        img, verso = ImageOps.flip(img), verso + ["ribaltata in verticale"]
    if a < 0:
        img, verso = ImageOps.mirror(img), verso + ["specchiata"]
    return img, verso


def _alto_visibile(img, top: float, bottom: float) -> float:
    from PIL import Image, ImageChops

    g = img.convert("L")
    bb = ImageChops.difference(g, Image.new("L", g.size, 255)).point(lambda v: 255 if v > 16 else 0).getbbox()
    if not bb:
        return top
    return top + (bottom - top) * bb[1] / g.size[1]


def _sovrapposti(a0, a1, b0, b1) -> bool:
    return min(a1, b1) > max(a0, b0)


def figure_della_pagina(
    pdf: Path, n: int, pg, tp, dest: Path, atto: str, num: str, sotto: float
) -> tuple[list, list, list]:
    import hashlib

    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_c

    d = cfg()["didascalie"]
    cart = dest / cfg()["figure"]
    cart.mkdir(parents=True, exist_ok=True)
    h = pg.height
    pagina = pdfium.PdfDocument(str(pdf))[n - 1]
    imm = []
    for k, o in enumerate((o for o in pagina.get_objects() if o.type == pdfium_c.FPDF_PAGEOBJ_IMAGE), 1):
        l, b, r, tt = o.get_bounds()
        if h - tt > h - sotto:
            continue
        imm.append(
            {
                "k": k,
                "obj": o,
                "x0": l,
                "x1": r,
                "top": h - tt,
                "bottom": h - b,
                "didascalia": None,
                "gruppo": None,
                "riquadro_didascalia": None,
            }
        )
    righe = []
    for w in sorted(pg.extract_words(), key=lambda w: (round(w["top"]), w["x0"])):
        if righe and abs(righe[-1][0]["top"] - w["top"]) <= 2:
            righe[-1].append(w)
        else:
            righe.append([w])
    frasi = []
    for rr in righe:
        rr.sort(key=lambda w: w["x0"])
        cur = [rr[0]]
        for w in rr[1:]:
            if w["x0"] - cur[-1]["x1"] > d["spazio"]:
                frasi.append(cur)
                cur = []
            cur.append(w)
        frasi.append(cur)
    F = [
        {
            "parole": f,
            "x0": f[0]["x0"],
            "x1": f[-1]["x1"],
            "top": min(w["top"] for w in f),
            "bottom": max(w["bottom"] for w in f),
        }
        for f in frasi
    ]
    blocchi = []
    for ii, m in enumerate(imm):
        for fi, f in enumerate(F):
            if m["bottom"] - 1 <= f["top"] <= m["bottom"] + d["distanza"] and _sovrapposti(
                f["x0"], f["x1"], m["x0"], m["x1"]
            ):
                b = next((b for b in blocchi if fi in b["frasi"]), None)
                if b is None:
                    b = {"frasi": {fi}, "immagini": set()}
                    blocchi.append(b)
                b["immagini"].add(ii)
    for b in blocchi:
        cresce = True
        while cresce:
            cresce = False
            x0 = min(F[x]["x0"] for x in b["frasi"])
            x1 = max(F[x]["x1"] for x in b["frasi"])
            fondo = max(F[x]["bottom"] for x in b["frasi"])
            for fi, f in enumerate(F):
                if (
                    fi not in b["frasi"]
                    and 0 <= f["top"] - fondo <= d["interlinea"]
                    and _sovrapposti(f["x0"], f["x1"], x0, x1)
                ):
                    b["frasi"].add(fi)
                    cresce = True
    uniti = []
    for b in blocchi:
        g = next((u for u in uniti if u["frasi"] & b["frasi"] or u["immagini"] & b["immagini"]), None)
        if g is None:
            uniti.append({"frasi": set(b["frasi"]), "immagini": set(b["immagini"])})
        else:
            g["frasi"] |= b["frasi"]
            g["immagini"] |= b["immagini"]
    elementi, discordi, riquadri, con_didascalia = [], [], [], set()
    for gi, b in enumerate(uniti, 1):
        fs = sorted(b["frasi"], key=lambda x: (round(F[x]["top"]), F[x]["x0"]))
        parole = [w for x in fs for w in F[x]["parole"]]
        didascalia = norm(" ".join(w["text"] for w in parole)) or None
        seconda = " ".join(
            tp.get_text_bounded(
                left=w["x0"] - 0.5, bottom=h - w["bottom"] - 0.5, right=w["x1"] + 0.5, top=h - w["top"] + 0.5
            )
            for w in parole
        )
        if _confrontabile(didascalia) != _confrontabile(seconda):
            discordi.append(
                {
                    "pagina": n,
                    "didascalia": didascalia,
                    "pdfium": seconda,
                    "solo_pdfminer": didascalia,
                    "solo_pdfium": seconda,
                }
            )
        riquadri += [[w["x0"], w["top"], w["x1"], w["bottom"]] for w in parole]
        cresce = len(b["immagini"]) > 1
        while cresce:
            cresce = False
            for ii, m in enumerate(imm):
                if ii in b["immagini"] or any(ii in u["immagini"] for u in uniti):
                    continue
                for jj in list(b["immagini"]):
                    o = imm[jj]
                    alt = min(m["bottom"] - m["top"], o["bottom"] - o["top"])
                    if (min(m["bottom"], o["bottom"]) - max(m["top"], o["top"])) >= alt / 2 and max(
                        m["x0"], o["x0"]
                    ) - min(m["x1"], o["x1"]) <= d["gruppo"]:
                        b["immagini"].add(ii)
                        cresce = True
                        break
        for ii in b["immagini"]:
            imm[ii]["didascalia"] = didascalia
            imm[ii]["riquadro_didascalia"] = (
                [
                    round(min(w["x0"] for w in parole), 2),
                    round(min(w["top"] for w in parole), 2),
                    round(max(w["x1"] for w in parole), 2),
                    round(max(w["bottom"] for w in parole), 2),
                ]
                if parole
                else None
            )
            imm[ii]["gruppo"] = "p%d-%d" % (n, gi) if len(b["immagini"]) > 1 else None
            con_didascalia.add(ii)
    for m in imm:
        m["img"], m["verso"] = bitmap_come_nella_pagina(m["obj"])
        m["alto"] = _alto_visibile(m["img"], m["top"], m["bottom"])
    fasce = []
    for m in sorted(imm, key=lambda m: m["alto"]):
        fa = next(
            (
                fa
                for fa in fasce
                if min(fa["bottom"], m["bottom"]) - max(fa["alto"], m["alto"])
                >= min(fa["bottom"] - fa["alto"], m["bottom"] - m["alto"]) / 2
            ),
            None,
        )
        if fa is None:
            fasce.append({"alto": m["alto"], "bottom": m["bottom"], "imm": [m]})
        else:
            fa["imm"].append(m)
    for fa in fasce:
        for m in sorted(fa["imm"], key=lambda m: m["x0"]):
            nome = "%s_all-%s_p%d_%d.png" % (atto, num, n, m["k"])
            m["img"].save(cart / nome)
            sha = hashlib.sha256((cart / nome).read_bytes()).hexdigest()
            elementi.append(
                {
                    "pagina": n,
                    "top": fa["alto"] + m["x0"] / 10000,
                    "tipo": "figura",
                    "file": nome,
                    "sha256": sha,
                    "dimensioni": list(m["img"].size),
                    "verso": m["verso"],
                    "didascalia": m["didascalia"],
                    "gruppo": m["gruppo"],
                    "riquadro_didascalia": m["riquadro_didascalia"],
                }
            )
    return elementi, discordi, riquadri


def contenuto_testo(num: str, spec: dict, pdf: Path, raddrizzate: dict | None = None) -> dict:
    import pdfplumber
    import pypdfium2 as pdfium

    pagine = list(range(spec["pagine"][0], spec["pagine"][1] + 1))
    doc_f = pdfium.PdfDocument(str(pdf))
    elementi, discordi, tolte, testo_disc = [], [], [], []
    geometriche = []
    extra = tuple(spec["edizione_atto"])
    with pdfplumber.open(str(pdf)) as doc:
        for n in pagine:
            pg = doc.pages[n - 1]
            h = pg.height
            tp = doc_f[n - 1].get_textpage()
            ts = pg.find_tables(
                {
                    "vertical_strategy": "lines",
                    "horizontal_strategy": "lines",
                    "explicit_vertical_lines": bordi_laterali(pg),
                    "explicit_horizontal_lines": bordi_orizzontali(pg),
                }
            )
            riq = [list(x.bbox) for x in ts]
            for k, tab in enumerate(ts, 1):
                a = tab.extract(y_tolerance=cfg()["tolleranza_righe"])
                celle, diff, righe_celle = [], [], {}
                for i, (riga_a, riga) in enumerate(zip(a, tab.rows)):
                    r = []
                    for j, (ca, cella) in enumerate(zip(riga_a, riga.cells)):
                        if cella is None:
                            r.append("")
                            continue
                        x0, top, x1, bottom = cella
                        cb = tp.get_text_bounded(left=x0, bottom=h - bottom, right=x1, top=h - top)
                        ruotato = _testo_ruotato(pg, cella)
                        if ruotato is not None:
                            ca = ruotato
                        if _confrontabile(ca) not in (_confrontabile(_senza_frammenti(cb)), _confrontabile(cb)):
                            diff.append({"riga": i, "colonna": j, "pdfminer": ca, "pdfium": cb})
                        r.append(unisci_righe(ca))
                        righe_celle[(i, j)] = _righe_cella(pg, cella)
                    celle.append(r)
                elementi.append(
                    {
                        "pagina": n,
                        "top": tab.bbox[1],
                        "tipo": "tabella",
                        "celle": celle,
                        "concorde": not diff,
                        "numero": k,
                        "righe_celle": righe_celle,
                        "riquadro": [round(v, 2) for v in tab.bbox],
                    }
                )
                if diff:
                    discordi.append({"pagina": n, "tabella": k, "celle": diff})
            if spec["tipo"] == "testo_e_figure":
                figure, disc_f, riq_f = figure_della_pagina(
                    pdf, n, pg, tp, spec["cartella"], spec["atto"], num, spec["immagini_edizione_sotto"]
                )
                elementi += figure
                testo_disc += disc_f
                riq += riq_f
            fuori = pg.filter(
                lambda o: (
                    not any(
                        q[0] - 1 <= o.get("x0", 0) <= q[2] + 1 and q[1] - 1 <= o.get("top", 0) <= q[3] + 1 for q in riq
                    )
                )
            )
            via = (raddrizzate or {}).get(n)
            if via is not None:
                fuori = fuori.filter(lambda o: o.get("object_type") != "char" or o["upright"])
            corpi = [(round(c["size"], 1), c["text"], c["top"]) for c in fuori.chars]
            linee = [ln for ln in fuori.extract_text_lines(y_tolerance=cfg()["tolleranza_righe"]) if norm(ln["text"])]
            if via is None and righe_spezzate(pg, linee):
                geometriche.append(n)
            righe = [(ln["top"], norm(ln["text"])) for ln in linee]
            richiami = richiami_in_apice(corpi)
            corpo = sorted(c["size"] for c in pg.chars)[len(pg.chars) // 2] if pg.chars else 0
            piccole = {
                k
                for k, ln in enumerate(linee)
                if max((c["size"] for c in ln["chars"]), default=corpo) < corpo - cfg()["differenza_corpo_nota"]
            }
            tenute, tolte_p = togli_edizione(
                [r for _, r in righe], richiami, note=True, apici=apici_qualsiasi(corpi), piccole=piccole, extra=extra
            )
            if via is not None:
                tolte_p = list(via) + tolte_p
            tolte.append({"pagina": n, "righe": tolte_p, "richiami_in_apice": sorted(richiami)})
            tutte_b = parole_pdfium(pdf, n, riq)
            ca_ = Counter(_confrontabile("".join(tenute)))
            cb_ = Counter(_confrontabile("".join(tutte_b))) - Counter(_confrontabile("".join(tolte_p)))
            if ca_ != cb_:
                testo_disc.append(
                    {
                        "pagina": n,
                        "pdfminer": tenute,
                        "pdfium": tutte_b,
                        "solo_pdfminer": "".join(sorted((ca_ - cb_).elements()))[:200],
                        "solo_pdfium": "".join(sorted((cb_ - ca_).elements()))[:200],
                    }
                )
            resto = list(tenute)
            for top, r in righe:
                if resto and r == resto[0]:
                    elementi.append({"pagina": n, "top": top, "tipo": "testo", "testo": resto.pop(0)})
            apici_riga = {(round(ln["top"], 2), norm(ln["text"])): _apici_della_riga(ln) for ln in linee}
            for el in elementi:
                if el["pagina"] == n and el["tipo"] == "testo" and "apici" not in el:
                    el["apici"] = apici_riga.get((round(el["top"], 2), el["testo"])) or []
            x1 = {(round(ln["top"], 2), norm(ln["text"])): ln["x1"] for ln in linee}
            destra = max(x1.values(), default=0)
            stile = {(round(ln["top"], 2), norm(ln["text"])): _stile(ln) for ln in linee}
            for el in elementi:
                if el["pagina"] == n and el["tipo"] == "testo" and "a_capo" not in el:
                    el["a_capo"] = (
                        x1.get((round(el["top"], 2), el["testo"]), 0) >= destra - cfg()["paragrafi"]["margine_a_capo"]
                    )
                    el["stile"] = stile.get((round(el["top"], 2), el["testo"]), (False, False))
                    el["titolo"] = el["stile"][0]
    elementi.sort(key=lambda e: (e["pagina"], e["top"]))
    elementi, richiami_dubbi = richiami_in_parentesi(elementi)
    elementi = unisci_paragrafi(unisci_note(riquadri_di_testo(elementi)))
    return {
        "allegato": num,
        "pagine": spec["pagine"],
        "elementi": elementi,
        "rubrica": rubrica_pdf(tolte),
        "tabelle_discordi": discordi,
        "richiami_dubbi": richiami_dubbi,
        "testo_discorde": testo_disc,
        "edizione_tolta": tolte,
        "pagine_ordine_geometrico": geometriche,
        "letture": {
            "tabelle": "griglia dalle linee disegnate (pdfplumber); testo delle celle pdfminer e PDFium",
            "testo": "pdfminer (pdfplumber) e PDFium",
        },
    }


def rubrica_pdf(tolte: list[dict]) -> str | None:
    if not tolte:
        return None
    righe, richiami = tolte[0]["righe"], set(tolte[0].get("richiami_in_apice") or [])
    teste = [k for k, r in enumerate(righe) if re.match(r"^ALLEGATO\s+(?:[IVXLC]+|\d+[A-Z]?)", r)]
    if not teste or teste[-1] + 1 >= len(righe):
        return None
    r = righe[teste[-1] + 1].strip()
    m = re.match(r"^(.*?\D)(\d+)$", r)
    if m and m.group(2) in richiami:
        r = m.group(1).strip()
    if re.match(r"^ALLEGATO\b|Pagina \d+ di \d+", r) or not re.search(r"[A-Za-zÀ-ÿ]", r):
        return None
    return r


def unisci_note(elementi: list[dict]) -> list[dict]:
    out, in_note = [], False
    for el in elementi:
        if el["tipo"] != "testo":
            in_note = False
            out.append(el)
            continue
        t = el["testo"]
        if re.match(r"^\(\d+\)", t) or t.strip().upper() == "NOTE":
            in_note = True
            out.append(dict(el))
            continue
        prec = out[-1] if out else None
        if (
            el.get("riquadro") is not None
            or re.match(cfg()["paragrafi"]["inizio"], t)
            or (t == t.upper() and re.search(r"[A-ZÀ-Ý]{3}", t))
        ):
            in_note = False
        if in_note and prec is not None and prec["tipo"] == "testo" and prec["pagina"] == el["pagina"]:
            sep = "" if prec["testo"].endswith("-") else " "
            if prec.get("testo_pdf") or el.get("testo_pdf"):
                prec["testo_pdf"] = prec.get("testo_pdf", prec["testo"]) + sep + el.get("testo_pdf", t)
            prec["testo"] = prec["testo"] + sep + t
            continue
        in_note = False
        out.append(el)
    return out


def _apici_della_riga(ln) -> list[tuple[int, int, str]]:
    t = norm(ln["text"])
    ch = [c for c in ln.get("chars") or [] if c["text"].strip()]
    pos = [i for i, c in enumerate(t) if not c.isspace()]
    if len(pos) != len(ch) or any(t[i] != norm(c["text"]) for i, c in zip(pos, ch)):
        return []
    out, k = [], 0
    while k < len(ch):
        rif = ch[k - 1] if k else next((c for c in ch if not c["text"].isdigit()), None)
        if (
            (ch[k]["text"].isdigit() or ch[k]["text"] in "-(½")
            and rif is not None
            and ch[k]["size"] <= rif["size"] * 0.8
            and (ch[k]["top"] <= rif["top"] + 0.5 or ch[k]["top"] + ch[k]["size"] / 2 < rif["top"] + rif["size"] / 2)
        ):
            j = k
            while (
                j + 1 < len(ch)
                and (ch[j + 1]["text"].isdigit() or ch[j + 1]["text"] in ",/½-)")
                and abs(ch[j + 1]["size"] - ch[k]["size"]) < 0.2
            ):
                j += 1
            out.append((pos[k], pos[j] + 1, t[pos[k] : pos[j] + 1]))
            k = j + 1
            continue
        k += 1
    return out


def _righe_cella(pg, cella) -> list[tuple[str, list]]:
    x0, top, x1, bottom = cella
    dentro = pg.filter(
        lambda o: (
            o.get("object_type") != "char"
            or (x0 <= (o["x0"] + o["x1"]) / 2 <= x1 and top <= (o["top"] + o["bottom"]) / 2 <= bottom)
        )
    )
    return [
        (norm(ln["text"]), _apici_della_riga(ln))
        for ln in dentro.extract_text_lines(y_tolerance=cfg()["tolleranza_righe"])
        if norm(ln["text"])
    ]


APICI = str.maketrans("0123456789-+=()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺⁼⁽⁾")


def apice(s: str) -> str:
    return s.translate(APICI)


def _marca(t: str, pezzi, modo: str) -> str:
    for a, b, s in reversed(pezzi):
        if s.startswith("("):
            if a > 0 and not t[a - 1].isspace():
                t = t[:a] + " " + t[a:]
            continue
        if modo == "nota":
            if not s.isdigit():
                continue
            t = "(%s)%s" % (s, t[b:]) if a == 0 else t[:a].rstrip() + " (%s)" % s + t[b:]
        elif a > 0:
            if s.isdigit() and a >= 2 and t[a - 1] == "-" and t[a - 2].isalpha():
                a, s = a - 1, "-" + s
            t = t[:a].rstrip() + apice(s) + t[b:]
    return t


def richiami_in_parentesi(elementi: list[dict]) -> tuple[list[dict], list[dict]]:
    note = {
        el["apici"][0][2]
        for el in elementi
        if el["tipo"] == "testo" and el.get("apici") and el["apici"][0][0] == 0 and el["apici"][0][2].isdigit()
    }
    modo = "nota" if note else "esponente"
    senza, massimo = [], 0
    for el in elementi:
        if el["tipo"] == "tabella":
            righe_celle = el.pop("righe_celle", None) or {}
            for (i, j), righe in sorted(righe_celle.items()):
                if not any(pz for _, pz in righe):
                    continue
                if modo == "nota":
                    for _, pz in righe:
                        for a, b, s in pz:
                            if s.isdigit() and s not in note:
                                senza.append(
                                    {
                                        "pagina": el["pagina"],
                                        "riga": el["celle"][i][j],
                                        "richiamo": s,
                                        "motivo": "senza la sua nota nell'allegato",
                                    }
                                )
                if _confrontabile(unisci_righe("\n".join(r for r, _ in righe))) != _confrontabile(el["celle"][i][j]):
                    continue
                nuovo = unisci_righe("\n".join(_marca(r, pz, modo) for r, pz in righe))
                if nuovo != el["celle"][i][j]:
                    el.setdefault("celle_pdf", []).append({"riga": i, "colonna": j, "testo_pdf": el["celle"][i][j]})
                    el["celle"][i][j] = nuovo
            continue
        ap = el.pop("apici", None) or []
        if not ap:
            continue
        if modo == "nota":
            for a, b, s in ap:
                if a == 0 or not s.isdigit():
                    continue
                if s not in note:
                    senza.append(
                        {
                            "pagina": el["pagina"],
                            "riga": el["testo"],
                            "richiamo": s,
                            "motivo": "senza la sua nota nell'allegato",
                        }
                    )
                elif int(s) <= massimo:
                    senza.append(
                        {
                            "pagina": el["pagina"],
                            "riga": el["testo"],
                            "richiamo": s,
                            "motivo": "fuori sequenza (dopo il richiamo %d): la nota (%s) c'è ma può non essere "
                            "quella giusta" % (massimo, s),
                        }
                    )
                massimo = max(massimo, int(s))
        t = _marca(el["testo"], ap, modo)
        if t != el["testo"]:
            el["testo_pdf"], el["testo"] = el["testo"], t
    return elementi, senza


def _stile(ln) -> tuple[bool, bool]:
    f = [c["fontname"] for c in ln.get("chars") or [] if c["text"].strip()]
    return (bool(f) and all("Bold" in x for x in f), bool(f) and all(re.search("Italic|Oblique", x) for x in f))


def riquadri_di_testo(elementi: list[dict]) -> list[dict]:
    out = []
    for el in elementi:
        if el["tipo"] == "tabella":
            piene = [
                j for j in range(max(len(r) for r in el["celle"])) if any(j < len(r) and r[j] for r in el["celle"])
            ]
            righe = [r[piene[0]] for r in el["celle"]] if len(piene) == 1 else []
            parole = sorted(len(r.split()) for r in righe if r)
            if parole and parole[len(parole) // 2] >= cfg()["paragrafi"]["parole_riquadro"]:
                el.pop("righe_celle", None)
                out += [
                    {
                        "pagina": el["pagina"],
                        "top": el["top"] + k / 1000,
                        "tipo": "testo",
                        "testo": r,
                        "riquadro": el["numero"],
                        "a_capo": None,
                    }
                    for k, r in enumerate(righe)
                    if r
                ]
                out[-1]["fine_riquadro"] = True
                continue
        out.append(el)
    return out


def unisci_paragrafi(elementi: list[dict]) -> list[dict]:
    inizio = re.compile(cfg()["paragrafi"]["inizio"])
    maiuscolo = lambda s: s == s.upper() and re.search(r"[A-ZÀ-Ý]{3}", s)
    out = []
    for el in elementi:
        k = len(out) - 1
        while k >= 0 and out[k]["tipo"] == "figura" and out[k]["pagina"] == el["pagina"]:
            k -= 1
        prec = out[k] if k >= 0 else None
        if (
            el["tipo"] == "testo"
            and prec is not None
            and prec["tipo"] == "testo"
            and prec["pagina"] in (el["pagina"], el["pagina"] - 1)
            and not inizio.match(el["testo"])
            and not maiuscolo(el["testo"])
            and not maiuscolo(prec["testo"])
            and not el.get("titolo")
            and not prec.get("titolo")
            and not ((prec.get("stile") or (False, False))[1] and not (el.get("stile") or (False, False))[1])
        ):
            if prec.get("riquadro") is not None or el.get("riquadro") is not None:
                continua = prec.get("riquadro") == el.get("riquadro") and not re.search(r"[.:]$", prec["testo"])
            else:
                continua = bool(prec.get("a_capo"))
            if continua:
                sep = "" if prec["testo"].endswith("-") and not prec["testo"].endswith(" -") else " "
                if prec.get("testo_pdf") or el.get("testo_pdf"):
                    prec["testo_pdf"] = prec.get("testo_pdf", prec["testo"]) + sep + el.get("testo_pdf", el["testo"])
                prec["testo"] = prec["testo"] + sep + el["testo"]
                prec["a_capo"] = el.get("a_capo")
                prec["righe_pdf"] = prec.get("righe_pdf", 1) + 1
                continue
        out.append(dict(el))
    for el in out:
        el.pop("a_capo", None)
        el.pop("fine_riquadro", None)
        el.pop("titolo", None)
        el.pop("stile", None)
    return out


def contenuto_figura(num: str, spec: dict, pdf: Path, dest: Path, atto: str) -> dict:
    import hashlib

    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_c

    cart = dest / cfg()["figure"]
    cart.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(pdf))
    elementi, tolte = [], []
    for n in range(spec["pagine"][0], spec["pagine"][1] + 1):
        pg = doc[n - 1]
        righe = [norm(r) for r in re.split(r"[\r\n]+", pg.get_textpage().get_text_range()) if norm(r)]
        tenute, tolte_p = togli_edizione(righe, set(), note=True, extra=tuple(spec["edizione_atto"]))
        tolte.append({"pagina": n, "righe": tolte_p, "richiami_in_apice": []})
        immagini = [o for o in pg.get_objects() if o.type == pdfium_c.FPDF_PAGEOBJ_IMAGE]
        for k, o in enumerate(immagini, 1):
            img, verso = bitmap_come_nella_pagina(o)
            nome = "%s_all-%s_p%d_%d.png" % (atto, num, n, k)
            img.save(cart / nome)
            sha = hashlib.sha256((cart / nome).read_bytes()).hexdigest()
            elementi.append(
                {
                    "pagina": n,
                    "top": 0,
                    "tipo": "figura",
                    "file": nome,
                    "sha256": sha,
                    "dimensioni": list(img.size),
                    "verso": verso,
                    "gruppo": None,
                }
            )
        elementi += [{"pagina": n, "top": 1, "tipo": "testo", "testo": t} for t in tenute]
    rub = rubrica_pdf(tolte)
    for e in elementi:
        if e["tipo"] == "figura":
            e["didascalia"] = rub
    entra = any(e["tipo"] == "figura" for e in elementi)
    return {
        "allegato": num,
        "pagine": spec["pagine"],
        "elementi": elementi,
        "rubrica": rub,
        "edizione_tolta": tolte,
        "tabelle_discordi": [],
        "testo_discorde": [],
        "richiami_dubbi": [],
        "controllo_indipendente": None,
        "entra": entra,
        "motivo": None if entra else "figura senza immagini",
        "letture": {"figura": "immagine incorporata nella pagina (PDFium, bitmap originale)"},
    }


def _conf_ocr(s: str | None) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", (s or "").lower())
    return re.sub(r"[\W_]+", "", "".join(c for c in s if not unicodedata.combining(c)))


def _pezzi_ufficiali(elementi: list[dict]) -> list[tuple[str, bool]]:
    pezzi = []
    for e in elementi:
        if e["tipo"] == "testo":
            pezzi.append((e["testo"], False))
        elif e["tipo"] == "tabella":
            pezzi += [(c, False) for riga in e["celle"] for c in riga if c]
        else:
            pezzi += [(e["didascalia"], False)] if e["didascalia"] else []
            pezzi += [(x, True) for x in e["testo_immagine"] if x]
    return pezzi


def _unita_ufficiali(elementi: list[dict]) -> list[list[str]]:
    unita = []
    for e in elementi:
        if e["tipo"] == "testo":
            unita.append([e["testo"]])
        elif e["tipo"] == "tabella":
            unita += [[c for c in riga if c] for riga in e["celle"]]
        elif e["didascalia"]:
            unita.append([e["didascalia"]])
    return unita


def _a_pezzi(c: str, celle: list[str], minimo: int) -> bool:
    if len(celle) < 2:
        return False
    memo = {}

    def da(i, k, pos):
        if i == len(c):
            return True
        if (i, k, pos) not in memo:
            ok = False
            for j in range(k, len(celle)):
                for n in range(len(c) - i, minimo - 1, -1):
                    q = celle[j].find(c[i : i + n], pos if j == k else 0)
                    if q >= 0 and da(i + n, j, q + n):
                        ok = True
                        break
                if ok:
                    break
            memo[(i, k, pos)] = ok
        return memo[(i, k, pos)]

    return da(0, 0, 0)


def _variante_punteggiatura(t: str, punt: str) -> str:
    return re.sub(
        r"(?<=\w)[%s](?=\w)" % re.escape(punt),
        lambda m: m.group(0) if t[m.start() - 1].isdigit() and t[m.end()].isdigit() else " ",
        t,
    )


def tu_sul_formex(elementi: list[dict], ocr: dict, celle_decise: list | None = None) -> dict:
    import unicodedata
    from difflib import SequenceMatcher

    c = cfg()["tu_sul_formex"]
    greche = str.maketrans(cfg()["seconda_lettura"]["greche_lette_latine"])
    resa = str.maketrans({"’": "'", "‘": "'", "−": "-", "–": "-", "—": "-", "×": "x"})

    def norm(s):
        return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s or "").translate(resa)).strip()

    letture = ("tesseract", "rapidocr")
    righe = [(pg, k, r) for pg in ocr["pagine"] for k, r in enumerate(pg["righe"], 1)]
    testi = {x: [norm(r[x]) for _, _, r in righe] for x in letture}
    conf = {x: [_conf_ocr(r[x]).translate(greche) for _, _, r in righe] for x in letture}
    parole = {x: set(re.findall(r"[^\W\d_]+", " ".join(testi[x]))) for x in letture}

    def dove_sta(s, x):
        return [i for i, t in enumerate(testi[x]) if re.search(r"(?<!\w)%s(?!\w)" % re.escape(s), t)]

    def pagine_della_cella(testo):
        cc = _conf_ocr(testo).translate(greche)
        return {
            righe[i][0]["pagina"]
            for x in letture
            for i, cr in enumerate(conf[x])
            if cr
            and SequenceMatcher(None, cc, cr, autojunk=False).find_longest_match(0, len(cc), 0, len(cr)).size
            >= c["tratto_pagina"]
        }

    def prova(s, contesti, pagine=None, prima=None):
        out = []
        for x in letture:
            tutte = dove_sta(s, x)
            ii = [i for i in tutte if pagine is None or righe[i][0]["pagina"] in pagine]
            if ii:
                i = max(
                    ii,
                    key=lambda i: (
                        prima is not None and (prima + " " + s) in testi[x][i],
                        max(SequenceMatcher(None, testi[x][i], norm(k), autojunk=False).ratio() for k in contesti),
                    ),
                )
                out.append(
                    {
                        "lettura": x,
                        "pagina": righe[i][0]["pagina"],
                        "riga": righe[i][1],
                        "testo": righe[i][2][x],
                        "bbox": righe[i][2]["bbox"],
                        "immagine": righe[i][0]["immagine_letta"],
                        "righe_con_la_stringa": [[righe[t][0]["pagina"], righe[t][1]] for t in tutte],
                    }
                )
        return out

    posti = []
    for e in elementi:
        if e["tipo"] == "testo":
            posti.append((e, None, None, "elemento %d (testo)" % e["ordine"]))
        elif e["tipo"] == "tabella":
            posti += [
                (e, i, j, "elemento %d (tabella, riga %d, cella %d)" % (e["ordine"], i + 1, j + 1))
                for i, riga in enumerate(e["celle"])
                for j, x in enumerate(riga)
                if x
            ]
        elif e["didascalia"]:
            posti.append((e, "didascalia", None, "elemento %d (didascalia)" % e["ordine"]))

    def leggi(e, i, j):
        return e["testo"] if i is None else e["didascalia"] if i == "didascalia" else e["celle"][i][j]

    def scrivi(e, i, j, v):
        if i is None:
            e["testo"] = v
        elif i == "didascalia":
            e["didascalia"] = v
        else:
            e["celle"][i][j] = v

    from collections import Counter

    decise = []
    for d in celle_decise or []:
        trovati = [(e, i, j, dv) for e, i, j, dv in posti if norm(leggi(e, i, j)) == norm(d["formex"])]
        if len(trovati) != 1:
            raise ValueError(
                "tu_sul_formex: cella decisa «%s» trovata %d volte nel Formex" % (d["formex"], len(trovati))
            )
        e, i, j, dv = trovati[0]
        f_parole, t_parole = norm(d["formex"]).split(" "), norm(d["tu"]).split(" ")
        nuove = [w for w in t_parole if w not in f_parole]
        pagine = pagine_della_cella(d["tu"])
        for w in nuove:
            if not all(any(righe[t][0]["pagina"] in pagine for t in dove_sta(w, x)) for x in letture):
                raise ValueError(
                    "tu_sul_formex: «%s» della cella decisa non sta in tutte e due le letture delle pagine "
                    "della cella %s" % (w, sorted(pagine))
                )
        decise.append(
            {
                "formex": leggi(e, i, j),
                "tu": d["tu"],
                "dove": dv,
                "decisione": d["decisione"],
                "posizione": [e["ordine"], i, j],
                "tolto": " ".join((Counter(f_parole) - Counter(t_parole)).elements()),
                "pagine_della_cella": sorted(pagine),
                "prova": [p for w in nuove for p in prova(w, [d["tu"]], pagine)],
            }
        )
        scrivi(e, i, j, d["tu"])

    latina = re.compile(r"[A-Za-zÀ-ÿ]{%d,}" % c["parola_minima"])
    sostituzioni, da_rivedere = {}, {}
    for e, i, j, dove in posti:
        cella = leggi(e, i, j)
        tok = norm(cella).split(" ")
        for k, t in enumerate(tok):
            varianti = [(t, _variante_punteggiatura(t, c["punteggiatura"]))]
            if k + 1 < len(tok) and not (t[-1:].isdigit() and tok[k + 1][:1].isdigit()):
                varianti += [(t + " " + tok[k + 1], t + p + " " + tok[k + 1]) for p in c["punteggiatura"]]
            for f, v in varianti:
                if v == f or any(dove_sta(f, x) for x in letture) or not all(dove_sta(v, x) for x in letture):
                    continue
                pagine = pagine_della_cella(cella)
                pr = prova(v, [cella], pagine, tok[k - 1] if k else None)
                if {p["lettura"] for p in pr} == set(letture):
                    sostituzioni.setdefault((f, v), []).append((dove, cella, sorted(pagine), pr))
            if latina.fullmatch(t) and not any(dove_sta(t, x) for x in letture):
                simili = sorted(
                    w
                    for w in parole["tesseract"] & parole["rapidocr"]
                    if abs(len(w) - len(t)) <= c["differenza_lunghezza"]
                    and w.lower() != t.lower()
                    and SequenceMatcher(None, w.lower(), t.lower()).ratio() >= c["somiglianza_parola"]
                )
                if simili:
                    da_rivedere.setdefault((t, tuple(simili)), []).append((dove, cella))
    for (f, v), voci in sostituzioni.items():
        dove = {d for d, _, _, _ in voci}
        modello = re.compile(r"(?<!\w)%s(?!\w)" % r"\s+".join(re.escape(x) for x in f.split(" ")))
        for e, i, j, d in posti:
            if d in dove:
                nuovo, quante = modello.subn(lambda m: v, leggi(e, i, j))
                if not quante:
                    raise ValueError("tu_sul_formex: «%s» non trovato nel testo di %s" % (f, d))
                scrivi(e, i, j, nuovo)
    return {
        "celle_decise": decise,
        "sostituzioni": [
            {"formex": f, "tu": v, "dove": d, "testo_formex": cella, "pagine_della_cella": pagine, "prova": pr}
            for (f, v), voci in sorted(sostituzioni.items())
            for d, cella, pagine, pr in voci
        ],
        "parole_da_rivedere": [
            {
                "formex": t,
                "simili_nel_tu": list(s),
                "dove": sorted({d for d, _ in dc}),
                "testo_formex": sorted({k for _, k in dc}),
                "prova": [dict(p, parola=w) for w in s for p in prova(w, [k for _, k in dc])],
            }
            for (t, s), dc in sorted(da_rivedere.items())
        ],
    }


def seconda_lettura_ocr(elementi: list[dict], ocr: dict) -> dict:
    from difflib import SequenceMatcher

    pezzi_f = _pezzi_ufficiali(elementi)
    pezzi = [p for p, _ in pezzi_f]
    conf = [_conf_ocr(p) for p in pezzi]
    tutto = "".join(conf)
    letture = ("tesseract", "rapidocr")
    seguito = {k: "".join(_conf_ocr(r[k]) for pg in ocr["pagine"] for r in pg["righe"]) for k in letture}
    edizione = [re.compile(p) for p in cfg()["edizione"]]
    minimo = cfg()["seconda_lettura"]["minimo_caratteri"]
    pezzo = cfg()["seconda_lettura"]["pezzo_minimo"]
    greche = str.maketrans(cfg()["seconda_lettura"]["greche_lette_latine"])
    unita = [[_conf_ocr(x).translate(greche) for x in u] for u in _unita_ufficiali(elementi)]
    tutto_greche = "".join(c.translate(greche) for c in conf)
    solo_nel_pezzo = cfg()["seconda_lettura"]["greche_solo_nel_pezzo"]
    greche_piu = str.maketrans(dict(cfg()["seconda_lettura"]["greche_lette_latine"], **solo_nel_pezzo))
    righe, concordi, discordi, di_edizione, corte = 0, 0, [], [], []
    concordi_greche, concordi_a_pezzi = [], []
    for pg in ocr["pagine"]:
        for k, r in enumerate(pg["righe"], 1):
            if any(p.search(r[x] or "") for p in edizione for x in letture):
                di_edizione.append({"pagina": pg["pagina"], "riga": k, "testo": r["tesseract"] or r["rapidocr"]})
                continue
            righe += 1
            cs = [_conf_ocr(r[x]) for x in letture]
            if max(len(c) for c in cs) < minimo:
                corte.append(
                    {"pagina": pg["pagina"], "riga": k, "tesseract": r["tesseract"], "rapidocr": r["rapidocr"]}
                )
                continue
            if any(len(c) >= minimo and c in tutto for c in cs):
                concordi += 1
                continue
            cg = [c.translate(greche) for c in cs]
            if any(len(c) >= minimo and c in tutto_greche for c in cg):
                concordi_greche.append({"pagina": pg["pagina"], "riga": k})
                continue
            if any(
                len(c) >= minimo and any(g in p for g in solo_nel_pezzo) and c in p.translate(greche_piu)
                for c in cg
                for p in conf
            ):
                concordi_greche.append({"pagina": pg["pagina"], "riga": k, "solo_nel_pezzo": True})
                continue
            if any(len(c) >= minimo and any(_a_pezzi(c, u, pezzo) for u in unita) for c in cg):
                concordi_a_pezzi.append({"pagina": pg["pagina"], "riga": k})
                continue
            migliore, punti = None, 0
            for p, c in zip(pezzi, conf):
                for x in cs:
                    if x:
                        m = SequenceMatcher(None, x, c, autojunk=False).find_longest_match(0, len(x), 0, len(c)).size
                        if m > punti:
                            migliore, punti = p, m
            discordi.append(
                {
                    "pagina": pg["pagina"],
                    "riga": k,
                    "bbox": r["bbox"],
                    "immagine": pg["immagine_letta"],
                    "tesseract": r["tesseract"],
                    "rapidocr": r["rapidocr"],
                    "testo_ufficiale": migliore,
                }
            )
    non_trovati = [p for p, c in zip(pezzi, conf) if c and not any(c in seguito[x] for x in letture)]
    da_immagini = [p for p, f in pezzi_f if f]
    non_trovati_immagini = [
        p for (p, f), c in zip(pezzi_f, conf) if f and c and not any(c in seguito[x] for x in letture)
    ]
    return {
        "righe": righe,
        "concordi": concordi,
        "concordi_greche": concordi_greche,
        "concordi_a_pezzi": concordi_a_pezzi,
        "pezzo_minimo": pezzo,
        "discordi": discordi,
        "corte": corte,
        "minimo": minimo,
        "pezzi": len(pezzi),
        "pezzi_da_immagini": len(da_immagini),
        "pezzi_non_trovati_da_immagini": len(non_trovati_immagini),
        "edizione": di_edizione,
        "pezzi_non_trovati": non_trovati,
        "letture": ocr["letture"],
    }


def contenuto_formex(num: str, spec: dict, dest: Path, atto: str) -> dict:
    import hashlib

    from parser.lettori.formex import Formex

    fx = spec["formex"]
    z = Path(fx["zip"])
    sha = hashlib.sha256(z.read_bytes()).hexdigest()
    if sha != fx["sha256"]:
        raise ValueError("allegato %s: il Formex %s non ha lo sha256 della configurazione" % (num, z))
    f = dest / ("%s_%s_ocr.json" % (atto, num))
    if not f.exists():
        raise ValueError(
            "allegato %s: %s assente, lanciare prima python -m parser.lettori.allegati_ocr" % (num, f.name)
        )
    tab_img, ricostruzione = None, None
    if "tabelle_da_immagine" in fx:
        fr = dest / ("%s_%s_tabelle_immagine.json" % (atto, num))
        if not fr.exists():
            raise ValueError(
                "allegato %s: %s assente (ricostruzione delle tabelle date come immagini)" % (num, fr.name)
            )
        tab_img = json.loads(fr.read_text(encoding="utf-8"))
        if set(tab_img) != set(fx["tabelle_da_immagine"]) or any(
            tab_img[k]["pagina"] != int(p) for k, p in fx["tabelle_da_immagine"].items()
        ):
            raise ValueError("allegato %s: %s non ha le immagini e le pagine della configurazione" % (num, fr.name))
        ricostruzione = {"file": fr.name, "sha256": hashlib.sha256(fr.read_bytes()).hexdigest()}
    F = Formex(z, tab_img)
    elementi = []
    for n in fx["allegati"]:
        elementi += F.elementi(n, fx["titoli"], dest / cfg()["figure"], "%s_all-%s" % (atto, num))
    for k, e in enumerate(elementi, 1):
        e["ordine"] = k
        if e.get("immagine_formex"):
            e["ricostruzione"] = ricostruzione
    ocr = json.loads(f.read_text(encoding="utf-8"))
    tu = tu_sul_formex(
        elementi,
        ocr,
        [d for d in cfg()["tu_sul_formex"]["celle_decise"] if d["atto"] == atto and str(d["allegato"]) == str(num)],
    )
    import copy

    per_lettura = copy.deepcopy(elementi)
    for d in tu["celle_decise"]:
        ordine, i, j = d["posizione"]
        e = next(x for x in per_lettura if x["ordine"] == ordine)
        if i is None:
            e["testo"] = d["formex"]
        elif i == "didascalia":
            e["didascalia"] = d["formex"]
        else:
            e["celle"][i][j] = d["formex"]
    sl = seconda_lettura_ocr(per_lettura, ocr)
    return {
        "allegato": num,
        "pagine": spec["pagine"],
        "elementi": elementi,
        "rubrica": None,
        "fonte": fx["fonte"],
        "file": z.name,
        "sha256": sha,
        "seconda_lettura": sl,
        "tu_sul_formex": tu,
        "tabelle_discordi": [],
        "testo_discorde": [],
        "richiami_dubbi": [],
        "controllo_indipendente": None,
        "edizione_tolta": [],
        "entra": True,
        "motivo": None,
        "letture": {
            "testo": "Formex 4: %s" % fx["fonte"],
            "seconda": "OCR del PDF della fonte: %s; %s" % (sl["letture"]["A"], sl["letture"]["B"]),
        },
    }


def pacchetto(dest: Path):
    out = {}
    for atto, ac in atti().items():
        pdf = pdf_atto(atto)
        out[atto] = {}
        for num, spec in ac["allegati"].items():
            num = str(num)
            spec = dict(
                spec,
                edizione_atto=ac["edizione"],
                atto=atto,
                cartella=dest,
                immagini_edizione_sotto=ac["immagini_edizione_sotto"] if spec["tipo"] == "testo_e_figure" else None,
            )
            if spec["tipo"] == "figura":
                out[atto][num] = contenuto_figura(num, spec, pdf, dest, atto)
                log.info(
                    "%s allegato %s: figura, %d elementi, entra %s",
                    atto,
                    num,
                    len(out[atto][num]["elementi"]),
                    out[atto][num]["entra"],
                )
                continue
            if spec["tipo"] == "formex":
                c = out[atto][num] = contenuto_formex(num, spec, dest, atto)
                log.info(
                    "%s allegato %s: dal testo ufficiale, %d elementi; seconda lettura OCR: %d righe su %d "
                    "concordi, %d pezzi del testo ufficiale non trovati",
                    atto,
                    num,
                    len(c["elementi"]),
                    c["seconda_lettura"]["concordi"],
                    c["seconda_lettura"]["righe"],
                    len(c["seconda_lettura"]["pezzi_non_trovati"]),
                )
                continue
            if spec["tipo"] == "immagine":
                f = dest / ("%s_%s_ocr.json" % (atto, num))
                if f.exists():
                    o = json.loads(f.read_text(encoding="utf-8"))
                    motivo = (
                        "pagine immagine: due letture OCR (%s; %s) concordi su %d righe di %d, in attesa della "
                        "revisione" % (o["letture"]["A"], o["letture"]["B"], o["concordi"], o["righe"])
                    )
                else:
                    log.warning(
                        "allegato %s: %s assente, lanciare prima python -m parser.lettori.allegati_ocr", num, f.name
                    )
                    motivo = "pagine immagine: letture OCR non ancora eseguite (python -m parser.lettori.allegati_ocr)"
                out[atto][num] = {"entra": False, "motivo": motivo}
                continue
            pagine = list(range(spec["pagine"][0], spec["pagine"][1] + 1))
            import pypdfium2 as pdfium

            doc_r = pdfium.PdfDocument(str(pdf))
            if any(_ruotata(doc_r[n - 1]) for n in pagine):
                f_r, registro = raddrizza(pdf, pagine, dest, tuple(spec["edizione_atto"]))
                via = {k: r["tolto"] for k, r in enumerate(registro, 1) if r["rotazione"]}
                c = _ripagina(contenuto_testo(num, dict(spec, pagine=[1, len(pagine)]), f_r, via), pagine)
                c["raddrizzate"] = registro
                rot = {r["pagina"]: r["rotazione"] for r in registro}
                for e in c["elementi"]:
                    for chiave in ("riquadro", "riquadro_didascalia"):
                        if e.get(chiave) and rot[e["pagina"]]:
                            w, h = doc_r[e["pagina"] - 1].get_size()
                            e[chiave] = riquadro_originale(e[chiave], rot[e["pagina"]], w, h)
            else:
                c = contenuto_testo(num, spec, pdf)
            c["controllo_indipendente"] = allegati_controllo.applica(c, pdf) if spec["controllo_cas"] else None
            entra = not c["tabelle_discordi"] and not c["testo_discorde"]
            c.update(
                entra=entra,
                motivo=None
                if entra
                else (
                    "celle discordi fra pdfminer e PDFium"
                    if c["tabelle_discordi"]
                    else "testo fuori dalle tabelle discorde"
                ),
            )
            out[atto][num] = c
            log.info(
                "%s allegato %s: %d elementi, %d tabelle discordi, %d pagine di testo discordi, entra %s",
                atto,
                num,
                len(c["elementi"]),
                len(c["tabelle_discordi"]),
                len(c["testo_discorde"]),
                entra,
            )
    decise = carica()["allegati_grafici"]["controllo_indipendente"]["correzioni"]
    fatte = [
        (c["pagina"], c["valore_pdf"])
        for per_atto in out.values()
        for v in per_atto.values()
        for c in (v.get("controllo_indipendente") or {}).get("correzioni", [])
    ]
    if sorted(fatte) != sorted((c["pagina"], c["valore"]) for c in decise):
        raise ValueError("correzioni decise %s, applicate %s" % ([(c["pagina"], c["valore"]) for c in decise], fatte))
    (dest / "pacchetto.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description="graphic annexes of the TU from the source PDF")
    ap.add_argument("--allegato", nargs="*")
    ap.add_argument(
        "--pacchetto", action="store_true", help="solo il contenuto per il lettore (senza Docling): pacchetto.json"
    )
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    pdf = pdf_atto(cfg()["atto_estrazione"])
    dest = cartella()
    dest.mkdir(parents=True, exist_ok=True)
    if a.pacchetto:
        pacchetto(dest)
        return 0
    for num, spec in atti()[cfg()["atto_estrazione"]]["allegati"].items():
        if a.allegato and str(num) not in a.allegato:
            continue
        if spec.get("tipo") == "immagine":
            continue
        r = estrai(str(num), spec, pdf)
        (dest / ("%s.json" % num)).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        log.info(
            "allegato %s: %d tabelle, %d concordi, %d discordanze di tabella, %d pagine di testo discordi",
            num,
            len(r["tabelle"]),
            sum(t["concorde"] for t in r["tabelle"]),
            len(r["discordanze_tabelle"]),
            len(r["discordanze_testo"]),
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
