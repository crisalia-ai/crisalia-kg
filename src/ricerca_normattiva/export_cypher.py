"""Generates the Cypher script that creates the graph from the CSV files."""

import argparse
import csv
import glob
import os
import sys

csv.field_size_limit(1 << 30)
SEP = "\x1f"
INDICI_CATENA = [
    ("part_atto", "Partizione", "atto"),
    ("iv_stato", "Intervallo", "stato"),
    ("iv_partizione", "Intervallo", "partizione"),
]


def q(nome):
    return "`%s`" % nome.replace("`", "``")


def colonna(intest):
    if ":" in intest:
        nome, _, tipo = intest.partition(":")
        return nome, tipo or ""
    return intest, "string"


def espressione(nome_csv, tipo):
    r = "r.%s" % q(nome_csv)
    if tipo in ("long", "int"):
        conv = "toInteger(%s)" % r
    elif tipo == "boolean":
        conv = "toBoolean(%s)" % r
    elif tipo == "date":
        conv = "date(%s)" % r
    elif tipo == "string[]":
        conv = "split(%s, char(31))" % r
    elif tipo in ("string", "ID"):
        conv = r
    else:
        raise ValueError("tipo di colonna non gestito: %s" % tipo)
    return "CASE %s WHEN '' THEN null ELSE %s END" % (r, conv)


def leggi_file(p):
    with open(p, encoding="utf-8", newline="") as f:
        rd = csv.reader(f)
        intest = next(rd)
        prima = next(rd, None)
    return intest, prima


def proprieta(intest):
    out = []
    for h in intest:
        nome, tipo = colonna(h)
        if tipo in ("ID", "LABEL", "START_ID", "END_ID", "TYPE"):
            continue
        out.append((nome, h, tipo))
    return out


def blocco_nodi(nome_file, intest, prima):
    iid = [h for h in intest if h.endswith(":ID")]
    il = intest.index(":LABEL")
    if len(iid) != 1:
        raise ValueError("%s: serve una colonna :ID" % nome_file)
    etichetta = (
        prima[il] if prima is not None else os.path.basename(nome_file)[len("nodi_") : -len(".csv")].capitalize()
    )
    nid, hid = colonna(iid[0])[0], iid[0]
    props = ["%s: %s" % (q(n), espressione(h, t)) for n, h, t in proprieta(intest)]
    return etichetta, (
        "// %s: nodi %s\nLOAD CSV WITH HEADERS FROM 'file:///%s' AS r\n"
        "CALL { WITH r CREATE (n:%s) SET n.%s = r.%s SET n += {%s} } IN TRANSACTIONS OF 10000 ROWS;\n"
        % (nome_file, etichetta, nome_file, q(etichetta), q(nid), q(hid), ", ".join(props))
    )


def blocco_archi(nome_file, intest, prima, etichette):
    tipo = (
        prima[intest.index(":TYPE")]
        if prima is not None
        else os.path.basename(nome_file)[len("archi_") : -len(".csv")].upper()
    )
    props = ["%s: %s" % (q(n), espressione(h, t)) for n, h, t in proprieta(intest)]
    lab = "|".join(q(e) for e in etichette)
    return tipo, (
        "// %s: archi %s\nLOAD CSV WITH HEADERS FROM 'file:///%s' AS r\n"
        "CALL { WITH r MATCH (a:%s {id: r.`:START_ID`}) MATCH (b:%s {id: r.`:END_ID`}) CREATE (a)-[x:%s]->(b) "
        "SET x += {%s} } "
        "IN TRANSACTIONS OF 10000 ROWS;\n" % (nome_file, tipo, nome_file, lab, lab, q(tipo), ", ".join(props))
    )


def genera(csv_dir, out):
    os.makedirs(out, exist_ok=True)
    nodi = sorted(glob.glob(os.path.join(csv_dir, "nodi_*.csv")))
    archi = sorted(glob.glob(os.path.join(csv_dir, "archi_*.csv")))
    if not nodi or not archi:
        raise SystemExit("CSV non trovati in %s" % csv_dir)
    etichette, sn = [], []
    for p in nodi:
        e, s = blocco_nodi(os.path.basename(p), *leggi_file(p))
        etichette.append(e)
        sn.append(s)
    sa, tipi = [], []
    for p in archi:
        t, s = blocco_archi(os.path.basename(p), *leggi_file(p), etichette=sorted(set(etichette)))
        tipi.append(t)
        sa.append(s)
    idx = [
        "// Indici: id di ogni etichetta (servono a trovare gli estremi degli archi) e quelli della catena "
        "di costruzione"
    ]
    for e in sorted(set(etichette)):
        idx.append("CREATE INDEX %s_id IF NOT EXISTS FOR (n:%s) ON (n.id);" % (e.lower(), q(e)))
    for nome, e, pr in INDICI_CATENA:
        idx.append("CREATE INDEX %s IF NOT EXISTS FOR (n:%s) ON (n.%s);" % (nome, q(e), q(pr)))
    idx.append("CALL db.awaitIndexes(1800);")
    scr = {"00_schema.cypher": "\n".join(idx) + "\n", "10_nodi.cypher": "\n".join(sn), "20_archi.cypher": "\n".join(sa)}
    for n, t in scr.items():
        with open(os.path.join(out, n), "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
    args = " ".join(
        ["--nodes=%s" % os.path.basename(p) for p in nodi] + ["--relationships=%s" % os.path.basename(p) for p in archi]
    )
    with open(os.path.join(out, "importa_admin.sh"), "w", encoding="utf-8", newline="\n") as f:
        f.write(
            "#!/bin/bash\n# Import veloce (quello della catena): da lanciare nella cartella dei CSV, con Neo4j "
            "5.26 fermo e JDK 21.\n"
            'set -euo pipefail\nneo4j-admin database import full neo4j %s \\\n  --id-type=string --array-delimiter="U+0'
            '01F" '
            "--multiline-fields=true --read-buffer-size=64m --overwrite-destination=true --skip-bad-relationships=false"
            " --skip-duplicate-nodes=false\n" % args
        )
    with open(os.path.join(out, "LEGGIMI_cypher.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(
            "Script di creazione generati dai CSV dell'esportazione (ricerca_normattiva.export_cypher).\n"
            "1. Copia o collega i CSV nella cartella import dell'istanza (server.directories.import).\n"
            "2. Con l'istanza vuota accesa: cypher-shell -f 00_schema.cypher; -f 10_nodi.cypher; -f 20_archi.cypher "
            "(in quest'ordine).\n"
            "   Oppure, via veloce, con Neo4j fermo: bash importa_admin.sh nella cartella dei CSV.\n"
            "   Campi lunghi: il testo di un Allegato arriva a ~28 MB in un campo. LOAD CSV richiede dbms.import.csv.bu"
            "ffer_size >= 32m\n"
            "   (default 2 MB); l'import veloce usa --read-buffer-size=64m (default 4 MB).\n"
            "Stato di verifica: vedi il rapporto della costruzione (la via LOAD CSV e' provata su un campione, "
            "non sul grafo intero).\n"
        )
    return {
        "etichette": sorted(set(etichette)),
        "tipi": sorted(set(tipi)),
        "file_nodi": len(nodi),
        "file_archi": len(archi),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    r = genera(a.csv, a.out)
    print(
        "export_cypher: %d file di nodi (%s), %d di archi (%s)"
        % (r["file_nodi"], ", ".join(r["etichette"]), r["file_archi"], ", ".join(r["tipi"]))
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
