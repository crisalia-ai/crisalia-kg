"""Checks, before the union, that every class G act has all its versions read."""

import csv
import json
import sys

L, G = sys.argv[1:3]
righe = [l for l in open(G, encoding="utf-8") if not l.startswith("#")]
m = []
for r in csv.DictReader(righe, delimiter="\t"):
    k = "%s_%s_%s" % (r["tipo"], r["anno"], r["codice"])
    s = json.load(open("%s/atti/%s.json" % (L, k))).get("spezzato") or {}
    if s.get("mancanti"):
        m.append((k, s["mancanti"]))
print("atti grandi con versioni mancanti:", m)
sys.exit(4 if m else 0)
