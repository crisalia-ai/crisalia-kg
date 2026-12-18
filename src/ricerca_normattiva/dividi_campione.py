"""Splits the catalogue into class SM (one act per process) and class G (large acts, split by version)."""

import argparse
import csv
import json

SOGLIA_MB = 70


def dividi(campione, out, toccati=None, soglia_mb=SOGLIA_MB):
    righe = [l for l in open(campione, encoding="utf-8") if not l.startswith("#")]
    rr = list(csv.DictReader(righe, delimiter="\t"))
    k = None
    if toccati:
        k = {l.split("\t")[0] for l in open(toccati, encoding="utf-8") if l.strip() and not l.startswith("chiave\t")}
    camp = {"SM": [], "G": []}
    for r in rr:
        if k is None or "%s_%s_%s" % (r["tipo"], r["anno"], r["codice"]) in k:
            camp["G" if int(r["bytes_xml"]) > soglia_mb * 10**6 else "SM"].append(r)
    for c, L in camp.items():
        L.sort(key=lambda r: -int(r["bytes_xml"]))
        with open("%s/campione_%s.tsv" % (out, c), "w", encoding="utf-8", newline="") as f:
            f.write("# classe %s della lettura (oltre %d MB: G), %d atti, da %s\n" % (c, soglia_mb, len(L), campione))
            w = csv.DictWriter(f, fieldnames=list(rr[0].keys()), delimiter="\t")
            w.writeheader()
            w.writerows(L)
    if k is not None and sum(len(v) for v in camp.values()) != len(k):
        raise SystemExit(
            "atti toccati non trovati nel campione: %d contro %d" % (sum(len(v) for v in camp.values()), len(k))
        )
    return {c: len(L) for c, L in camp.items()}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--campione", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--toccati", default=None)
    ap.add_argument("--soglia-mb", dest="soglia_mb", type=int, default=SOGLIA_MB)
    a = ap.parse_args(argv)
    print(json.dumps(dividi(a.campione, a.out, a.toccati, a.soglia_mb)))


if __name__ == "__main__":
    main()
