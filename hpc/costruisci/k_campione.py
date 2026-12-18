"""Decides which K checks apply on a sample build."""

import json
import re
import sys


def non_decidono(md):
    righe = re.findall(r"^\| (K\w*|classi) \| (vale|non vale) \|", open(md, encoding="utf-8").read(), re.M)
    if not righe:
        raise SystemExit("nessuna riga K in %s" % md)
    return [k for k, x in righe if x == "non vale"]


def decidi(controlli_json, nd):
    c = json.load(open(controlli_json, encoding="utf-8"))
    rossi = [k["id"] for k in c["controlli"] if k["esito"] == "FAILED"]
    return [k for k in rossi if k not in nd], [k for k in rossi if k in nd]


if __name__ == "__main__":
    nd = non_decidono(sys.argv[1])
    if len(sys.argv) > 2 and sys.argv[2] == "--decidi":
        dec, non = decidi(sys.argv[3], nd)
        print(
            "K rossi che decidono: %s; K rossi che non decidono (K_CAMPIONE): %s" % (dec or "nessuno", non or "nessuno")
        )
        sys.exit(1 if dec else 0)
    print(" ".join(nd))
