"""Builds the RDF subset of two codes and runs the SPARQL form of the example queries on it."""

import gzip
import json
import sys

import pyoxigraph as ox
import yaml

parti, cy, rq, out = sys.argv[1:5]
cfg = yaml.safe_load(open(cy))
D = cfg["namespace"]["dati"]
V = cfg["namespace"]["vocabolario"]
ATTI = ["rd-1942-262", "rd-1930-1398"]
PREF = tuple("<" + D + a + s for a in ATTI for s in ("/", "%23", "@", ">"))


def righe(nome):
    with gzip.open(f"{parti}/{nome}.nt.gz", "rt", encoding="utf-8") as f:
        yield from f


sel = []
for nome in [
    "nodi_atto",
    "nodi_partizione",
    "nodi_intervallo",
    "nodi_evento",
    "archi_contiene",
    "archi_ha_intervallo",
    "archi_evento",
    "archi_causato_da",
]:
    for l in righe(nome):
        if l.startswith(PREF):
            sel.append(l)
VID = f" <{V}id> "
for l in righe("nodi_atto"):
    if VID in l:
        sel.append(l)
DEST = f" <{V}destinazione> "
nov = set()
for l in righe("archi_novella"):
    if DEST in l:
        o = l.split(DEST, 1)[1]
        if o.startswith(PREF):
            nov.add(l.split(" ", 1)[0])
for l in righe("archi_novella"):
    if l.split(" ", 1)[0] in nov:
        sel.append(l)
st = ox.Store()
st.load("".join(sel).encode("utf-8"), format=ox.RdfFormat.N_TRIPLES)
open(f"{out}/SOTTOINSIEME.nt", "w", encoding="utf-8").writelines(sorted(set(sel)))
P = f"""PREFIX v: <{V}>
PREFIX eli: <http://data.europa.eu/eli/ontology#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
"""
Q_VIG = (
    P
    + """SELECT ?partition ?state ?in_force ?since ?text WHERE {
  ?art v:id $ART ; v:di_atto ?act .
  ?art eli:has_part* ?p . ?p eli:is_realized_by ?i . ?p v:id ?partition .
  ?i v:stato ?state ; v:dal ?dal . OPTIONAL { ?i v:al ?al } OPTIONAL { ?i v:testo ?text }
  FILTER(?dal <= $D && (!BOUND(?al) || ?al >= $D))
  OPTIONAL { ?act v:osservato_fino_al ?oss }
  BIND(IF(?state = "non_letto" || (BOUND(?oss) && $D > xsd:date(?oss)), "unknown",
       IF(?state = "vigente", "in force", "not in force")) AS ?in_force)
  BIND(STR(?dal) AS ?since)
} ORDER BY ?partition"""
)
Q_STO = (
    P
    + """SELECT ?dal (COUNT(DISTINCT ?p) AS ?parts) (GROUP_CONCAT(DISTINCT ?state; separator="|") AS ?states)
  (GROUP_CONCAT(DISTINCT ?mid; separator="|") AS ?by_event) (GROUP_CONCAT(DISTINCT ?nov; separator="|") AS ?by_novella) WHERE {
  ?art v:id $ART . ?art eli:has_part* ?p . ?p eli:is_realized_by ?i ; v:di_atto ?act . ?act v:id ?actid .
  ?i v:dal ?d ; v:stato ?state . BIND(STR(?d) AS ?dal)
  OPTIONAL { ?act v:evento ?e . ?e v:data ?ed ; v:causato_da ?m . ?m v:id ?mid .
             FILTER(?ed + "P15D"^^xsd:dayTimeDuration >= ?d && ?ed <= ?d && ?mid != ?actid) }
  OPTIONAL { ?nv a v:Novella ; v:sorgente ?a ; v:destinazione ?p ; v:dal ?nd . ?a v:id ?aid .
             FILTER(?nd = ?d && ?aid != ?actid)
             FILTER NOT EXISTS { ?nv v:flag "novella_senza_cambiamento" }
             OPTIONAL { ?nv v:tipo_ricavato ?tr }
             BIND(CONCAT(?aid, " (", COALESCE(?tr, "-"), ")") AS ?nov) }
} GROUP BY ?dal ORDER BY ?dal"""
)


def esegui(q, **par):
    for k, x in par.items():
        q = q.replace("$" + k, x)
    res = st.query(q)
    vs = [x.value for x in res.variables]
    return [{k: (b[k].value if b[k] is not None else None) for k in vs} for b in res]


ref = json.load(open(rq, encoding="utf-8"))
rap = [
    "# SPARQL sul sottoinsieme (codice civile, codice penale) contro le 2 query Cypher di queries/\n",
    f"triple nel sottoinsieme: {len(st)} (righe selezionate {len(sel)}, NOVELLA {len(nov)})\n",
]
ok = True
for d in ref["dates"]:
    got = esegui(Q_VIG, ART=f'"{ref["article"]}"', D=f'"{d}"^^xsd:date')
    exp = ref["in_force"][d]["rows"]
    norm = lambda r: (r["partition"], r["state"], r["in_force"], r["since"], r["text"])
    eq = [norm(r) for r in got] == [norm(r) for r in exp]
    ok &= eq
    rap.append(
        f"\n## Testo in vigore, {ref['article']}, d = {d}: {len(got)} righe SPARQL, {len(exp)} righe Cypher, "
        f"{'UGUALI' if eq else 'DIVERSE'}\n"
    )
    if not eq:
        for a, b in zip(got, exp):
            if norm(a) != norm(b):
                rap.append(f"- SPARQL {norm(a)}\n- Cypher {norm(b)}\n")
                break
got = esegui(Q_STO, ART=f'"{ref["history_article"]}"')
exp = ref["history"]["rows"]
sp = lambda s: sorted(x for x in (s or "").split("|") if x)
g2 = [(r["dal"], int(r["parts"]), sp(r["states"]), sp(r["by_event"]), sp(r["by_novella"])) for r in got]
e2 = [(r["dal"], r["parts"], sorted(r["states"]), sorted(r["by_event"]), sorted(r["by_novella"])) for r in exp]
eq = g2 == e2
ok &= eq
rap.append(
    f"\n## Storia, {ref['history_article']}: {len(g2)} righe SPARQL, {len(e2)} righe Cypher, {'UGUALI' if eq else 'DIVERSE'}\n"
)
for a in g2:
    rap.append(f"- {a}\n")
if not eq:
    rap.append("\nCypher:\n")
    rap += [f"- {b}\n" for b in e2]
rap.append(f"\nESITO: {'PASSED' if ok else 'FAILED'}\n")
open(f"{out}/SPARQL.md", "w", encoding="utf-8").write("".join(rap))
open(f"{out}/q_vigente.rq", "w").write(Q_VIG)
open(f"{out}/q_storia.rq", "w").write(Q_STO)
print("".join(rap))
