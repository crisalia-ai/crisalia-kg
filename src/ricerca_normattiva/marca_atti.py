"""Per-act outcome of the checks, written on the Atto nodes."""

import argparse
import csv
import glob
import json
import os
import re
import zlib

RX = re.compile(r'"atto":\s*"([^"]+)"')


def atto(p):
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    buf = b""
    with open(p, "rb") as f:
        while True:
            c = f.read(1 << 14)
            if not c:
                return None
            buf += d.decompress(c)
            m = RX.search(buf.decode("utf-8", "ignore"))
            if m:
                return m.group(1)


def righe_dagli_atti(u):
    out = []
    for f in sorted(glob.glob(u + "/atti/*.json")):
        d = json.load(open(f, encoding="utf-8"))
        out.append({"chiave": os.path.basename(f)[:-5], "ok": str(bool(d.get("verde")))})
    return out


def marca(righe, u, dis_tsv, out):
    from ricerca_normattiva import reading_report as PA

    dis = (
        {r["chiave"]: r["id"] for r in csv.DictReader(open(dis_tsv, encoding="utf-8"), delimiter="\t")}
        if dis_tsv
        else {}
    )
    n = {"atti": 0, "verdi": 0, "rossi": 0, "senza_storico": 0}
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["id", "chiave", "ok", "cause", "causa_dettaglio"])
        for r in righe:
            k = r["chiave"]
            try:
                aid = dis.get(k) or atto("%s/storico/%s.json.gz" % (u, k))
            except FileNotFoundError:
                aid = None
            if not aid:
                n["senza_storico"] += 1
                continue
            n["atti"] += 1
            if r["ok"] == "True":
                n["verdi"] += 1
                w.writerow([aid, k, "true", "", ""])
                continue
            n["rossi"] += 1
            c = PA.cause_atto(json.load(open("%s/atti/%s.json" % (u, k), encoding="utf-8")))
            classi = sorted({x.split(":")[0].strip() for x in c})
            primo = next(iter(c.items()))
            w.writerow(
                [
                    aid,
                    k,
                    "false",
                    "\u001f".join(classi),
                    ("%s | %s" % primo)[:300].replace("\t", " ").replace("\n", " "),
                ]
            )
    return n


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--unione", required=True)
    ap.add_argument("--disambiguati", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--atti-tsv", dest="atti_tsv", default="")
    a = ap.parse_args(argv)
    righe = (
        list(csv.DictReader(open(a.atti_tsv, encoding="utf-8"), delimiter="\t"))
        if a.atti_tsv
        else righe_dagli_atti(a.unione)
    )
    print(json.dumps(marca(righe, a.unione, a.disambiguati, a.out)))


if __name__ == "__main__":
    main()
