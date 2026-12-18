"""Counts nodes per label and relationships per type on the running Neo4j instance and writes them as JSON."""

import json
import os
import sys

from neo4j import GraphDatabase

d = GraphDatabase.driver("bolt://127.0.0.1:%s" % sys.argv[1], auth=("neo4j", os.environ["NEO4J_PASSWORD"]))
with d.session() as s:
    nodi = {r["l"]: r["n"] for r in s.run("MATCH (n) UNWIND labels(n) AS l RETURN l, count(*) AS n ORDER BY l")}
    archi = {r["t"]: r["n"] for r in s.run("MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS n ORDER BY t")}
d.close()
json.dump(
    {"nodi_per_etichetta": nodi, "archi_per_tipo": archi, "nodi": sum(nodi.values()), "archi": sum(archi.values())},
    open(sys.argv[2], "w"),
    indent=1,
    sort_keys=True,
)
print(json.dumps({"nodi": sum(nodi.values()), "archi": sum(archi.values())}))
