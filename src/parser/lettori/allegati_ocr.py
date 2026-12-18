"""Reads annexes printed as page images with two independent OCR engines compared line by line."""

from __future__ import annotations

import argparse
import csv
import io
import json
import logging
import re
import subprocess
from pathlib import Path

from parser.config import RADICE, carica, percorso
from parser.lettori.pdf_allegati import cartella, cfg, norm

log = logging.getLogger("parser.allegati_ocr")


def _ocr_cfg() -> dict:
    return cfg()["ocr"]


def _tesseract(args: list[str], immagine: Path) -> str:
    t = _ocr_cfg()["tesseract"]
    r = subprocess.run(
        [t["eseguibile"], str(immagine), "stdout"] + args,
        capture_output=True,
        text=True,
        env={"TESSDATA_PREFIX": t["tessdata"], "OMP_THREAD_LIMIT": "1"},
        check=True,
    )
    return r.stdout


def rotazione(immagine: Path) -> int:
    m = re.search(r"Rotate:\s*(\d+)", _tesseract(["--psm", "0"], immagine))
    if m is None:
        raise ValueError("OSD di Tesseract senza «Rotate» per %s" % immagine)
    return int(m.group(1))


def lettura_tesseract(immagine: Path) -> list[dict]:
    t = _ocr_cfg()["tesseract"]
    tsv = _tesseract(["-l", t["lingua"], "--psm", str(t["psm"]), "-c", "tessedit_create_tsv=1"], immagine)
    righe = {}
    for r in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if r["level"] != "5" or not (r["text"] or "").strip():
            continue
        k = (int(r["block_num"]), int(r["par_num"]), int(r["line_num"]))
        x0, y0 = int(r["left"]), int(r["top"])
        x1, y1 = x0 + int(r["width"]), y0 + int(r["height"])
        g = righe.setdefault(k, {"parole": [], "bbox": [x0, y0, x1, y1]})
        g["parole"].append((x0, r["text"]))
        b = g["bbox"]
        g["bbox"] = [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1)]
    return [
        {"testo": norm(" ".join(p for _, p in sorted(g["parole"]))), "bbox": g["bbox"]}
        for _, g in sorted(righe.items(), key=lambda kv: (kv[1]["bbox"][1], kv[1]["bbox"][0]))
    ]


_RAPID = None


def lettura_rapidocr(immagine: Path) -> list[dict]:
    global _RAPID
    if _RAPID is None:
        from rapidocr import EngineType, RapidOCR

        _RAPID = RapidOCR(
            params={
                "Det.engine_type": EngineType.TORCH,
                "Cls.engine_type": EngineType.TORCH,
                "Rec.engine_type": EngineType.TORCH,
            }
        )
    r = _RAPID(str(immagine))
    out = []
    for box, txt in zip(r.boxes if r.boxes is not None else [], r.txts or []):
        xs, ys = [float(p[0]) for p in box], [float(p[1]) for p in box]
        out.append({"testo": norm(txt), "bbox": [round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))]})
    return out


def versioni_rapidocr() -> dict:
    import importlib.metadata as md

    attese = carica()["estrai"]["versioni"]["ocr"]
    trovate = {p: md.version(p) for p in ("rapidocr", "torch")}
    diverse = {p: (str(attese[p]), v) for p, v in trovate.items() if str(attese[p]) != v}
    if diverse:
        raise RuntimeError(
            "RapidOCR: versioni diverse da quelle fissate in configs/parser.yaml (estrai.versioni.ocr), "
            "attesa → trovata: %s" % "; ".join("%s %s → %s" % (k, a, b) for k, (a, b) in sorted(diverse.items()))
        )
    return trovate


def righe_rapidocr(immagine: Path) -> list[str]:
    return [r["testo"] for r in lettura_rapidocr(immagine) if r["testo"].strip()]


def _parole(t: str) -> list[str]:
    import unicodedata

    t = unicodedata.normalize("NFKC", t)
    t = t.replace("’", "'").replace("‘", "'").replace("`", "'").replace("–", "-").replace("—", "-").replace("−", "-")
    t = t.replace("￾", " ").replace("￿", " ").replace("­", "")
    t = re.sub(r"[{}\[\]|_]", " ", t)
    out = []
    for w in t.split():
        w = re.sub(r"^[^\w]+|[^\w]+$", "", w)
        if w:
            out.append(w)
    return out


def confrontabile(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").replace("’", "'").replace("‘", "'"))


def abbina(righe_a: list[dict], riquadri_b: list[dict], soglia: float) -> list[dict]:
    assegnati = {i: [] for i in range(len(righe_a))}
    soli_b = []
    for q in riquadri_b:
        migliore, valore = None, soglia
        for i, a in enumerate(righe_a):
            ax0, ay0, ax1, ay1 = a["bbox"]
            bx0, by0, bx1, by1 = q["bbox"]
            if min(ax1, bx1) <= max(ax0, bx0):
                continue
            v = (min(ay1, by1) - max(ay0, by0)) / max(1.0, min(ay1 - ay0, by1 - by0))
            if v >= valore:
                migliore, valore = i, v
        if migliore is None:
            soli_b.append(q)
        else:
            assegnati[migliore].append(q)
    out = []
    for i, a in enumerate(righe_a):
        qs = sorted(assegnati[i], key=lambda q: q["bbox"][0])
        tb = " ".join(q["testo"] for q in qs) if qs else None
        out.append(
            {
                "bbox": a["bbox"],
                "tesseract": a["testo"],
                "rapidocr": tb,
                "concorde": tb is not None and confrontabile(a["testo"]) == confrontabile(tb),
                "piu_righe": _piu_righe(qs),
            }
        )
    for q in soli_b:
        out.append(
            {"bbox": q["bbox"], "tesseract": None, "rapidocr": q["testo"], "concorde": False, "piu_righe": False}
        )
    out.sort(key=lambda r: (r["bbox"][1], r["bbox"][0]))
    return out


def _piu_righe(riquadri: list[dict]) -> bool:
    for i, p in enumerate(riquadri):
        for q in riquadri[i + 1 :]:
            sovr = min(p["bbox"][3], q["bbox"][3]) - max(p["bbox"][1], q["bbox"][1])
            if sovr < 0.5 * min(p["bbox"][3] - p["bbox"][1], q["bbox"][3] - q["bbox"][1]):
                return True
    return False


def togli_righe_edizione(righe: list[dict]) -> tuple[list[dict], list[dict]]:
    pat = [re.compile(x) for x in cfg()["edizione"]]
    tenute, tolte, in_richiami = [], [], False
    for r in righe:
        testi = [r[k] or "" for k in ("tesseract", "rapidocr")]
        if any(p.search(s) for p in pat for s in testi):
            tolte.append(r)
            in_richiami = in_richiami or any(re.match(r"^Richiami all", s) for s in testi)
            continue
        if in_richiami and any(re.match(r"^-\s*Art\.", s) for s in testi):
            tolte.append(r)
            continue
        in_richiami = False
        tenute.append(r)
    return tenute, tolte


def leggi_allegato(num: str, spec: dict, pdf: Path) -> dict:
    import pypdfium2 as pdfium

    oc = _ocr_cfg()
    dest = Path(oc["pagine_rasterizzate"])
    dest = dest if dest.is_absolute() else RADICE / dest
    dest.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(pdf))
    pagine = []
    for n in range(spec["pagine"][0], spec["pagine"][1] + 1):
        img = doc[n - 1].render(scale=oc["dpi"] / 72).to_pil()
        orig = dest / ("allegato_%s_p%d.png" % (num, n))
        img.save(orig)
        rot = rotazione(orig)
        letta = orig
        ruotata = dest / ("allegato_%s_p%d_ruotata.png" % (num, n))
        if rot:
            letta = ruotata
            img.rotate(-rot, expand=True).save(letta)
        elif ruotata.exists():
            ruotata.unlink()
        righe = abbina(lettura_tesseract(letta), lettura_rapidocr(letta), oc["sovrapposizione_verticale"])
        righe, edizione = togli_righe_edizione(righe)
        conc = sum(r["concorde"] for r in righe)
        log.info("allegato %s p. %d (rotazione %d): %d righe, %d concordi", num, n, rot, len(righe), conc)
        rel = lambda f: str(f.relative_to(RADICE)) if f.is_relative_to(RADICE) else str(f)
        pagine.append(
            {
                "pagina": n,
                "rotazione": rot,
                "immagine": rel(orig),
                "immagine_letta": rel(letta),
                "righe": righe,
                "concordi": conc,
                "discordi": len(righe) - conc,
                "edizione": edizione,
            }
        )
    return {
        "allegato": num,
        "pdf": pdf.name,
        "dpi": oc["dpi"],
        "pagine": pagine,
        "letture": {
            "A": "Tesseract %s, lingua %s, psm %s"
            % (_versione_tesseract(), oc["tesseract"]["lingua"], oc["tesseract"]["psm"]),
            "B": "RapidOCR (PP-OCR, torch)",
        },
        "righe": sum(len(p["righe"]) for p in pagine),
        "concordi": sum(p["concordi"] for p in pagine),
    }


def _versione_tesseract() -> str:
    t = _ocr_cfg()["tesseract"]
    r = subprocess.run(
        [t["eseguibile"], "--version"],
        capture_output=True,
        text=True,
        check=True,
        env={"TESSDATA_PREFIX": t["tessdata"]},
    )
    return (r.stdout or r.stderr).split()[1]


def main(argv=None):
    ap = argparse.ArgumentParser(description="allegati in pagine immagine: due letture OCR")
    ap.add_argument("--allegato", nargs="*")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    for atto, ac in cfg()["atti"].items():
        pdf = percorso("source_raw") / ac["pdf"]
        for num, spec in ac["allegati"].items():
            num = str(num)
            if spec["tipo"] != "immagine" or (a.allegato and num not in a.allegato):
                continue
            r = dict(leggi_allegato(num, spec, pdf), atto=atto)
            (cartella() / ("%s_%s_ocr.json" % (atto, num))).write_text(
                json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8"
            )
        log.info("allegato %s: %d righe, %d concordi", num, r["righe"], r["concordi"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
