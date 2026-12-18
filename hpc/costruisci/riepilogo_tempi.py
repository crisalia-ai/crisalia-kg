"""Merges the timing tables of the build phases into one summary."""

import glob
import os
import sys
from datetime import datetime

COL = ["fase", "job", "task", "nodo", "inizio", "fine", "secondi", "secondi_cpu", "ore_cpu", "picco_MB", "rc"]
ORDINE = [
    "ambiente",
    "scarica",
    "catalogo",
    "base",
    "sm",
    "gp",
    "gw",
    "gr",
    "unione_controllo",
    "unione",
    "esporta",
    "conta_allegati",
    "marca",
    "cypher",
    "import",
    "avvio_a",
    "verifica_manifest",
    "indici",
    "marca_in_grafo",
    "impronta_a",
    "neo4j_a_picco",
    "dump",
    "load",
    "avvio_b",
    "impronta_b",
    "controlli_k",
    "classi_v1",
    "conteggi",
    "neo4j_b_picco",
    "finale",
]


def t(s):
    return datetime.fromisoformat(s)


def main(out):
    righe = []
    for f in sorted(glob.glob(os.path.join(out, "log", "tempi", "*__*.tsv"))):
        for l in open(f, encoding="utf-8"):
            p = l.rstrip("\n").split("\t")
            if len(p) == len(COL):
                righe.append(dict(zip(COL, p)))
    righe.sort(key=lambda r: (ORDINE.index(r["fase"]) if r["fase"] in ORDINE else 99, r["inizio"], int(r["task"])))
    with open(os.path.join(out, "log", "tempi.tsv"), "w", encoding="utf-8") as w:
        w.write("\t".join(COL) + "\n")
        for r in righe:
            w.write("\t".join(r[c] for c in COL) + "\n")
    per = {}
    for r in righe:
        per.setdefault(r["fase"], []).append(r)
    with open(os.path.join(out, "log", "tempi_riepilogo.tsv"), "w", encoding="utf-8") as w:
        w.write(
            "fase\tn_righe\tore_cpu\tsecondi_max_task\tpicco_MB_max\tprimo_inizio\tultima_fine\tsecondi_orologio\trc_no"
            "n_zero\n"
        )
        tot_cpu = 0.0
        for fase in sorted(per, key=lambda x: ORDINE.index(x) if x in ORDINE else 99):
            R = per[fase]
            sec = [float(r["secondi"]) for r in R if r["secondi"] not in ("-", "")]
            cpu = sum(float(r["ore_cpu"]) for r in R)
            tot_cpu += cpu
            ini, fin = min(r["inizio"] for r in R), max(r["fine"] for r in R)
            orol = (t(fin) - t(ini)).total_seconds()
            w.write(
                "%s\t%d\t%.3f\t%.1f\t%.0f\t%s\t%s\t%.0f\t%d\n"
                % (
                    fase,
                    len(R),
                    cpu,
                    max(sec) if sec else 0,
                    max(float(r["picco_MB"]) for r in R),
                    ini,
                    fin,
                    orol,
                    sum(1 for r in R if r["rc"] not in ("0", "")),
                )
            )
        if righe:
            ini, fin = min(r["inizio"] for r in righe), max(r["fine"] for r in righe)
            w.write(
                "TOTALE\t%d\t%.3f\t-\t-\t%s\t%s\t%.0f\t-\n"
                % (len(righe), tot_cpu, ini, fin, (t(fin) - t(ini)).total_seconds())
            )
    print("tempi: %d righe, %d fasi" % (len(righe), len(per)))


if __name__ == "__main__":
    main(sys.argv[1])
