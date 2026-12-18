"""Fingerprint of the graph: SHA-256 over canonical rows of every node and relationship."""

import argparse
import hashlib
import json
import os
import time

M = 1 << 256


def val(v):
    if isinstance(v, (list, tuple)):
        return [val(x) for x in v]
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)


def riga(x):
    return int.from_bytes(
        hashlib.sha256(
            json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).digest(),
        "big",
    )


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=0)
    ap.add_argument("--uri", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--previsti", default="")
    a = ap.parse_args(argv)
    from neo4j import GraphDatabase

    t0 = time.time()
    pw = os.environ.get("NEO4J_PASSWORD")
    if not pw:
        auth = os.environ.get("NEO4J_AUTH", "")
        if not auth.startswith("neo4j/"):
            raise SystemExit("password assente: serve NEO4J_PASSWORD o NEO4J_AUTH=neo4j/<password> nell'ambiente")
        pw = auth[len("neo4j/") :]
    d = GraphDatabase.driver(a.uri or "bolt://127.0.0.1:%d" % a.porta, auth=("neo4j", pw))
    sn = sa = nn = na = 0
    senza_id = 0
    with d.session(fetch_size=20000) as s:
        for r in s.run("MATCH (n) RETURN labels(n) AS l, properties(n) AS p"):
            p = r["p"]
            if "id" not in p:
                senza_id += 1
            sn = (sn + riga([sorted(r["l"]), {k: val(v) for k, v in p.items()}])) % M
            nn += 1
        t1 = time.time()
        for r in s.run("MATCH (x)-[e]->(y) RETURN type(e) AS t, x.id AS a, y.id AS b, properties(e) AS p"):
            sa = (sa + riga([r["t"], r["a"], r["b"], {k: val(v) for k, v in r["p"].items()}])) % M
            na += 1
    d.close()
    base = {"nodi": nn, "archi": na, "somma_nodi": "%064x" % sn, "somma_archi": "%064x" % sa}
    out = dict(
        base,
        impronta=hashlib.sha256(json.dumps(base, sort_keys=True).encode()).hexdigest(),
        nodi_senza_id=senza_id,
        secondi_nodi=round(t1 - t0, 1),
        secondi=round(time.time() - t0, 1),
        metodo="somma mod 2^256 degli sha256 delle righe canoniche (impronta_normattiva.py)",
    )
    if a.out:
        json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps(out, indent=1))
    if a.previsti:
        att = dict(x.strip().split("=", 1) for x in open(a.previsti) if "=" in x and not x.startswith("#"))
        ok = str(nn) == att["NODI"] and str(na) == att["ARCHI"] and out["impronta"] == att["IMPRONTA"]
        print("IMPRONTA: %s" % ("OK" if ok else "DIVERSA"))
        raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
