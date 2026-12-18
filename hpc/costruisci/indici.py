"""Creates the Neo4j indexes used by the checks and waits until they are online."""

import os
import sys

from neo4j import GraphDatabase

INDICI = (
    "CREATE INDEX part_id IF NOT EXISTS FOR (p:Partizione) ON (p.id)",
    "CREATE INDEX atto_id IF NOT EXISTS FOR (a:Atto) ON (a.id)",
    "CREATE INDEX part_atto IF NOT EXISTS FOR (p:Partizione) ON (p.atto)",
    "CREATE INDEX iv_stato IF NOT EXISTS FOR (i:Intervallo) ON (i.stato)",
    "CREATE INDEX iv_partizione IF NOT EXISTS FOR (i:Intervallo) ON (i.partizione)",
    "CREATE INDEX amb_id IF NOT EXISTS FOR (x:Ambiguo) ON (x.id)",
)
d = GraphDatabase.driver("bolt://127.0.0.1:%s" % sys.argv[1], auth=("neo4j", os.environ["NEO4J_PASSWORD"]))
with d.session() as s:
    for c in INDICI:
        s.run(c).consume()
    s.run("CALL db.awaitIndexes(1800)").consume()
d.close()
