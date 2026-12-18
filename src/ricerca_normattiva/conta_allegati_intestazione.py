"""Counts acts whose derived repeal date comes from an annex made only of a heading and repealed parts."""

import argparse
import collections
import glob
import gzip
import json
import os


def conta(storici):
    atti, per_regola = [], collections.Counter()
    for f in sorted(glob.glob(os.path.join(storici, "*.json.gz"))):
        with gzip.open(f, "rt", encoding="utf-8") as g:
            d = json.load(g)
        r = d.get("vigenza_ricavata") or {}
        if r.get("allegati_solo_intestazione"):
            atti.append(
                {
                    "atto": d.get("atto"),
                    "data": r.get("data_abrogazione_ricavata"),
                    "abrogato_da": r.get("abrogato_da_ricavato"),
                    "regola": r.get("regola_data_ricavata"),
                    "allegati": r["allegati_solo_intestazione"][:5],
                }
            )
            per_regola[r.get("regola_data_ricavata")] += 1
    return {
        "atti_cambiati_dalla_regola_1b_allegato": len(atti),
        "per_regola_data_ricavata": dict(per_regola),
        "esempi": atti[:50],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--storici", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    es = conta(a.storici)
    json.dump(es, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(
        "atti cambiati dalla regola 1b (allegato con la sola intestazione):",
        es["atti_cambiati_dalla_regola_1b_allegato"],
    )


if __name__ == "__main__":
    main()
