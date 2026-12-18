"""Merges the reading outputs into one folder of per-act histories, checked against the sample manifest."""

import argparse
import collections
import csv
import hashlib
import json
import os
import sys


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def chiavi_del_campione(p):
    righe = [l for l in open(p, encoding="utf-8") if not l.startswith("#")]
    return sorted("%s_%s_%s" % (r["tipo"], r["anno"], r["codice"]) for r in csv.DictReader(righe, delimiter="\t"))


def unisci(nuova, campione, out, etichetta="nuova", base=None, toccati_tsv=None):
    chiavi = chiavi_del_campione(campione)
    intera = base is None
    if intera:
        toccati = {k: "" for k in chiavi}
    else:
        toccati = {
            r["chiave"]: r["motivi"] for r in csv.DictReader(open(toccati_tsv, encoding="utf-8"), delimiter="\t")
        }
    mancanti = [k for k in toccati if not os.path.exists("%s/atti/%s.json" % (nuova, k))]
    if mancanti:
        print("atti senza la lettura:", len(mancanti), mancanti[:20])
        sys.exit(3)
    orig = (
        {}
        if intera
        else {
            r["chiave"]: r["origine"]
            for r in csv.DictReader(open(base + "/MANIFEST_LETTURA.tsv", encoding="utf-8"), delimiter="\t")
        }
    )
    for s in ("atti", "storico"):
        os.makedirs("%s/%s" % (out, s), exist_ok=True)
    n = collections.Counter()
    with open(out + "/MANIFEST_LETTURA.tsv.tmp", "w", encoding="utf-8") as m:
        m.write("chiave\torigine\tmotivi\tsha256_atto\tsha256_storico\n")
        for k in chiavi:
            nuovo = k in toccati
            o = etichetta if nuovo else orig[k]
            n[o] += 1
            coppie = []
            for d, est in (("atti", ".json"), ("storico", ".json.gz")):
                if nuovo:
                    q0 = "%s/%s/%s%s" % (nuova, d, k, est)
                    p = os.path.realpath(q0) if os.path.lexists(q0) else ""
                else:
                    q0 = "%s/%s/%s%s" % (base, d, k, est)
                    p = os.path.realpath(q0) if os.path.lexists(q0) else ""
                coppie.append((p, "%s/%s/%s%s" % (out, d, k, est)))
            for p, q in coppie:
                if os.path.lexists(q):
                    os.remove(q)
                if p and os.path.exists(p):
                    os.symlink(p, q)
            pa, ps = coppie[0][0], coppie[1][0]
            if not (ps and os.path.exists(ps)):
                n["senza_storico"] += 1
            m.write(
                "%s\t%s\t%s\t%s\t%s\n"
                % (
                    k,
                    o,
                    toccati.get(k, ""),
                    sha(pa) if nuovo else "-",
                    sha(ps) if (nuovo and ps and os.path.exists(ps)) else "-",
                )
            )
    os.replace(out + "/MANIFEST_LETTURA.tsv.tmp", out + "/MANIFEST_LETTURA.tsv")
    json.dump(dict(n), open(out + "/UNIONE.json", "w"), indent=1)
    return dict(n)


def main(argv=None):
    ap = argparse.ArgumentParser()
    for k in ("nuova", "campione", "out"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--etichetta", default="nuova")
    ap.add_argument("--base", default=None)
    ap.add_argument("--toccati", default=None)
    a = ap.parse_args(argv)
    if (a.base is None) != (a.toccati is None):
        ap.error("--base e --toccati vanno insieme")
    print(json.dumps(unisci(a.nuova, a.campione, a.out, a.etichetta, a.base, a.toccati)))


if __name__ == "__main__":
    main()
