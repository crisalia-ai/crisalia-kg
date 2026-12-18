"""Independent check of the N-Triples file with pyoxigraph and rdflib, compared with the build counts."""

import gzip
import json
import sys
from collections import Counter

import pyoxigraph as ox
import yaml

nt, cj, cy = sys.argv[1:4]
cfg = yaml.safe_load(open(cy))
V = cfg["namespace"]["vocabolario"]
ELI = cfg["ontologie"]["eli"]["iri"]
TIME = cfg["ontologie"]["time"]["iri"]
RT = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
n = 0
tipi = Counter()
pred = Counter()
lunghe = []
GRANDE = 8 * 2**20


def conta(trip):
    global n
    for p, o in trip:
        n += 1
        pred[p] += 1
        if p == RT:
            tipi[o] += 1


def leggi_blocco(b):
    conta((q.predicate.value, q.object.value) for q in ox.parse(b"".join(b), format=ox.RdfFormat.N_TRIPLES))


def rdflib_riga(l):
    import rdflib

    g = rdflib.Graph()
    g.parse(data=l.decode("utf-8"), format="nt")
    assert len(g) == 1, "riga lunga: attesa 1 tripla"
    conta((str(p), str(o)) for s, p, o in g)


buf = []
tot = 0
with gzip.open(nt, "rb") as f:
    for l in f:
        if len(l) > GRANDE:
            lunghe.append(len(l))
            rdflib_riga(l)
            continue
        buf.append(l)
        tot += len(l)
        if tot > 64 * 2**20:
            leggi_blocco(buf)
            buf = []
            tot = 0
    if buf:
        leggi_blocco(buf)
ref = json.load(open(cj))
print(
    f"# Verifica del file RDF\n\nfile: {nt}\ntriple lette (sintassi N-Triples valida, parser pyoxigraph {ox.__version__}; righe oltre 8 MiB con rdflib: {len(lunghe)}, lunghezze {lunghe}): {n}\n"
)
print(
    "## Istanze per classe contro i conteggi della costruzione\n\n| classe | istanze nel RDF | atteso (conteggi.json) "
    "| esito |\n|---|---|---|---|"
)
ok = True
previsti = {
    **{V + k: x for k, x in ref["nodi_per_etichetta"].items()},
    V + "Novella": ref["archi_per_tipo"]["NOVELLA"],
    V + "Modifica": ref["archi_per_tipo"]["MODIFICA"],
    V + "Abrogazione": ref["archi_per_tipo"]["ABROGATO_DA"],
    V + "Citazione": ref["archi_per_tipo"]["CITA"],
    V + "CitazioneAmbigua": ref["archi_per_tipo"]["CITA_AMBIGUA"],
}
for k, x in sorted(previsti.items()):
    es = "OK" if tipi[k] == x else "DIFF"
    ok &= es == "OK"
    print(f"| {k.replace(V, 'v:')} | {tipi[k]} | {x} | {es} |")
print(
    "\n## Archi senza proprieta': triple per predicato contro archi_per_tipo\n\n| tipo | predicato | triple "
    "| atteso | esito |\n|---|---|---|---|---|"
)
for ty, p in [
    ("CONTIENE", ELI + "has_part"),
    ("HA_INTERVALLO", ELI + "is_realized_by"),
    ("SEGUE", TIME + "before"),
    ("HA_ALLEGATO", ELI + "has_annex"),
    ("EVENTO", V + "evento"),
    ("CAUSATO_DA", V + "causato_da"),
]:
    x = ref["archi_per_tipo"][ty]
    es = "OK" if pred[p] == x else "DIFF"
    ok &= es == "OK"
    print(f"| {ty} | {p} | {pred[p]} | {x} | {es} |")
print("\n## Tutti i tipi rdf:type\n\n| tipo | istanze |\n|---|---|")
for k, x in sorted(tipi.items()):
    print(f"| {k} | {x} |")
print("\n## Tutti i predicati\n\n| predicato | triple |\n|---|---|")
for k, x in sorted(pred.items()):
    print(f"| {k} | {x} |")
print(f"\nESITO: {'PASSED' if ok else 'FAILED'}")
