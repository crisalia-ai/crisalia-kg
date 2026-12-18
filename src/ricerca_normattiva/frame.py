"""Lists the acts in the downloaded zip files, one row per editorial code."""

import argparse
import collections
import csv
import glob
import json
import os
import re
import zipfile

RX_FILE = re.compile(r"^(?P<cart>[^/]+)/(?P<gu>\d{4}-\d{2}-\d{2})_(?P<cod>[^_/]+)_(?P<resto>.*)\.xml$")
COLONNE = [
    "codice",
    "tipo",
    "anno",
    "decennio",
    "denominazione",
    "data_atto",
    "numero",
    "gu",
    "cartella",
    "n_versioni",
    "bytes_xml",
    "zip",
]


def anno_cartella(cartella):
    m = re.search(r"_(\d{4})\d{4}_", cartella + "_")
    return int(m.group(1)) if m else None


def righe_zip(z, tipo, anno):
    acc = {}
    with zipfile.ZipFile(z) as zf:
        for i in zf.infolist():
            if i.is_dir():
                continue
            m = RX_FILE.match(i.filename)
            if not m:
                k = ("?", i.filename)
                acc[k] = {"gu": "", "n": 1, "b": i.file_size}
                continue
            k = (m.group("cart"), m.group("cod"))
            r = acc.setdefault(k, {"gu": m.group("gu"), "n": 0, "b": 0})
            r["n"] += 1
            r["b"] += i.file_size
    for (cart, cod), r in acc.items():
        p = cart.rsplit("_", 2)
        den = p[0] if len(p) == 3 else ""
        data = p[1] if len(p) == 3 else ""
        num = p[2] if len(p) == 3 else ""
        a = (
            int(anno)
            if str(anno).isdigit() and int(anno) > 0
            else (anno_cartella(cart) or (int(r["gu"][:4]) if r["gu"] else 0))
        )
        yield {
            "codice": cod,
            "tipo": tipo,
            "anno": a,
            "decennio": a // 10 * 10,
            "denominazione": den,
            "data_atto": data,
            "numero": num,
            "gu": r["gu"],
            "cartella": cart,
            "n_versioni": r["n"],
            "bytes_xml": r["b"],
            "zip": z,
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalogo", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    tutte = []
    for f in sorted(glob.glob(a.catalogo + "/manifest/*.json")):
        n = os.path.basename(f)[:-5]
        if re.match(r".*_\d{4}_\d\d$", n):
            continue
        m = json.load(open(f, encoding="utf-8"))
        for p in m["parti"] if m.get("spezzata_per_mese") else [m]:
            tutte += list(righe_zip(p["zip"], m["tipo"], m["anno"]))
    per_cod = collections.defaultdict(list)
    for r in tutte:
        per_cod[(r["tipo"], r["anno"], r["codice"])].append(r)
    frame, doppi = [], 0
    for k in sorted(per_cod):
        v = sorted(per_cod[k], key=lambda r: (-r["n_versioni"], r["cartella"]))
        frame.append(v[0])
        doppi += len(v) - 1
    print("codici presenti in piu' celle (atti diversi):", len(frame) - len({r["codice"] for r in frame}))
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLONNE, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(frame)
    print(
        "righe zip",
        len(tutte),
        "codici",
        len(frame),
        "righe doppie tolte",
        doppi,
        "versioni",
        sum(r["n_versioni"] for r in frame),
        "bytes",
        sum(r["bytes_xml"] for r in frame),
    )
    st = collections.Counter((r["tipo"], r["decennio"]) for r in frame)
    print("strati tipo-decennio", len(st), "tipi", len({k[0] for k in st}))
    print("denominazioni", collections.Counter((r["tipo"], r["denominazione"]) for r in frame).most_common(80))
    gr = sorted(frame, key=lambda r: -r["bytes_xml"])[:15]
    print("piu' grandi", [(r["codice"], r["tipo"], r["n_versioni"], r["bytes_xml"]) for r in gr])
    tot = sum(r["bytes_xml"] for r in frame)
    so = sorted((r["bytes_xml"] for r in frame), reverse=True)
    print("quota bytes top 10/100/1000", sum(so[:10]) / tot, sum(so[:100]) / tot, sum(so[:1000]) / tot)
    print(
        "strati piccoli: N=1",
        sum(1 for n in st.values() if n == 1),
        "N<=5",
        sum(1 for n in st.values() if n <= 5),
        "N<=50",
        sum(1 for n in st.values() if n <= 50),
    )


if __name__ == "__main__":
    main()
