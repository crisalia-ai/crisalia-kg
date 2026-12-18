"""Outcome of a build: compares fingerprints A and B and the expected values of the configuration."""

import csv
import gzip
import hashlib
import json
import os
import sys
from datetime import datetime


def sha_gz(p):
    h = hashlib.sha256()
    with gzip.open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main(out):
    A = json.load(open(out + "/grafo/impronta_A.json"))
    B = json.load(open(out + "/grafo/impronta_B.json"))
    att = {
        "nodi": os.environ.get("CFG_ATTESO_NODI", ""),
        "archi": os.environ.get("CFG_ATTESO_ARCHI", ""),
        "impronta": os.environ.get("CFG_ATTESO_IMPRONTA", ""),
    }
    res = {
        "A": {k: A[k] for k in ("nodi", "archi", "impronta")},
        "B": {k: B[k] for k in ("nodi", "archi", "impronta")},
        "A_uguale_B": all(A[k] == B[k] for k in ("nodi", "archi", "somma_nodi", "somma_archi", "impronta")),
        "atteso": att,
    }
    ok = res["A_uguale_B"]
    if att["impronta"]:
        res["uguale_atteso"] = (
            str(A["nodi"]) == att["nodi"] and str(A["archi"]) == att["archi"] and A["impronta"] == att["impronta"]
        )
        ok = ok and res["uguale_atteso"]
    else:
        res["uguale_atteso"] = None
    ref = os.environ.get("CFG_ATTESO_UNIONE_RIFERIMENTO", "")
    if ref:
        chiavi = [
            r["chiave"]
            for r in csv.DictReader(open(out + "/unione/MANIFEST_LETTURA.tsv", encoding="utf-8"), delimiter="\t")
        ]
        uguali = diversi = mancanti = 0
        esempi = []
        for k in chiavi:
            p, q = "%s/unione/storico/%s.json.gz" % (out, k), "%s/storico/%s.json.gz" % (ref, k)
            if not (os.path.exists(p) and os.path.exists(q)):
                mancanti += 1
                if len(esempi) < 20:
                    esempi.append([k, "manca in " + ("nuova" if not os.path.exists(p) else "riferimento")])
                continue
            if sha_gz(p) == sha_gz(q):
                uguali += 1
            else:
                diversi += 1
                if len(esempi) < 20:
                    esempi.append([k, "contenuto diverso"])
        res["storici"] = {
            "riferimento": ref,
            "atti": len(chiavi),
            "uguali": uguali,
            "diversi": diversi,
            "mancanti": mancanti,
            "esempi": esempi,
            "metodo": "sha256 del contenuto decompresso di unione/storico/<chiave>.json.gz",
        }
        ok = ok and diversi == 0 and mancanti == 0
    kc = os.environ.get("CFG_CONTROLLI_K_CAMPIONE", "")
    cj = out + "/controlli/CONTROLLI.json"
    if kc and os.path.exists(cj):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import k_campione

        nd = k_campione.non_decidono(kc)
        dec, non = k_campione.decidi(cj, nd)
        res["controlli_K"] = {
            "regola": kc,
            "non_decidono": nd,
            "rossi_che_decidono": dec,
            "rossi_che_non_decidono": non,
        }
        ok = ok and not dec
    elif os.path.exists(cj):
        c = json.load(open(cj))
        res["controlli_K"] = {"regola": "tutti i K bloccanti", "rossi_bloccanti": c["rossi_bloccanti"]}
        ok = ok and c["ok"]
    res["esito"] = "PASSED" if ok and (att["impronta"] or ref) else ("NO_REFERENCE" if ok else "FAILED")
    json.dump(res, open(out + "/ESITO_RIPRODUZIONE.json", "w"), indent=1)
    with open(out + "/STATO.tsv", "a") as f:
        f.write(
            "riproduzione\t%s\t%s\t%s\t%s\n"
            % (
                os.environ.get("SLURM_JOB_ID", "0"),
                res["esito"],
                datetime.now().astimezone().isoformat(timespec="seconds"),
                "ESITO_RIPRODUZIONE.json: A=B %s, uguale all'atteso %s" % (res["A_uguale_B"], res["uguale_atteso"]),
            )
        )
    print(json.dumps(res, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
