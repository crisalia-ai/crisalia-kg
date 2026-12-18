"""Writes the per-act outcome of the checks (MARCA_ATTI.tsv) on the Atto nodes of the running instance."""

import csv
import json
import os
import sys

from neo4j import GraphDatabase

porta, tsv, out = sys.argv[1:4]
d = GraphDatabase.driver("bolt://127.0.0.1:%s" % porta, auth=("neo4j", os.environ["NEO4J_PASSWORD"]))
R = list(csv.DictReader(open(tsv, encoding="utf-8"), delimiter="\t"))
n = 0
with d.session() as s:
    for i in range(0, len(R), 5000):
        b = [
            {
                "id": r["id"],
                "v": r["ok"] == "true",
                "c": [x for x in r["cause"].split("\u001f") if x],
                "d": r["causa_dettaglio"] or None,
            }
            for r in R[i : i + 5000]
        ]
        n += s.run(
            "UNWIND $b AS r MATCH (a:Atto {id: r.id}) SET a.verde_controlli = r.v, a.cause_rosso = r.c, a.causa_dettagl"
            "io = r.d "
            "RETURN count(a) AS n",
            b=b,
        ).single()["n"]
    letti = s.run("MATCH (a:Atto {letto:true}) RETURN count(a) AS n").single()["n"]
    senza = s.run("MATCH (a:Atto {letto:true}) WHERE a.verde_controlli IS NULL RETURN count(a) AS n").single()["n"]
    verdi = s.run("MATCH (a:Atto {verde_controlli:true}) RETURN count(a) AS n").single()["n"]
d.close()
json.dump(
    {"righe": len(R), "atti_marcati": n, "atti_letti": letti, "letti_senza_marca": senza, "verdi_controlli": verdi},
    open(out, "w"),
)
