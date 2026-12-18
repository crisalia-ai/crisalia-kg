"""Check K: an act with articles in the AKN body and no partition in the graph stops the build."""

import argparse
import csv
import os
import sys

USCITA_K = 5


def atti_k(storici):
    out = []
    for s in storici:
        if s.get("partizioni"):
            continue
        art = s.get("articoli_corpo_akn")
        if art is None:
            continue
        v = [n for n in art.values() if n]
        if v:
            out.append((s["atto"], s.get("codice", ""), max(v), len(v), len(art)))
    return out


def non_misurabili(storici):
    return sorted(s["atto"] for s in storici if not s.get("partizioni") and s.get("articoli_corpo_akn") is None)


def leggi_dichiarati(p):
    if not p:
        return {}
    righe = [r for r in open(p, encoding="utf-8").read().split("\n") if r.strip() and not r.startswith("#")]
    return {r.split("\t")[0]: (r.split("\t") + [""])[1] for r in righe[1:]} if righe else {}


def esegui(storici, out, dichiarati_tsv=""):
    storici = list(storici)
    k = atti_k(storici)
    nm = non_misurabili(storici)
    dich = leggi_dichiarati(dichiarati_tsv)
    for dest, righe in (
        (
            out,
            [["atto", "codice", "articoli_max", "versioni_con_articoli", "versioni", "dichiarato"]]
            + [list(r) + [dich.get(r[0], "")] for r in sorted(k)],
        ),
        (out + ".non_misurabili", [["atto"]] + [[a] for a in nm]),
    ):
        tmp = dest + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            csv.writer(f, delimiter="\t", lineterminator="\n").writerows(righe)
        os.replace(tmp, dest)
    non_dich = [r for r in k if r[0] not in dich]
    print(
        "controllo K: atti con <article> nel corpo e 0 partizioni: %d (dichiarati %d, non dichiarati %d); elenco %s"
        % (len(k), len(k) - len(non_dich), len(non_dich), out),
        flush=True,
    )
    print(
        "controllo K: atti senza partizioni e senza il dato sugli articoli (non misurabili): %d; elenco %s.non_misurabi"
        "li" % (len(nm), out),
        flush=True,
    )
    if non_dich:
        raise SystemExit(
            "controllo K fallito: %d atti con <article> nel corpo AKN e 0 partizioni, non dichiarati (primi: %s)"
            % (len(non_dich), ", ".join(r[0] for r in sorted(non_dich)[:5]))
        )
    return k


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--storici", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dichiarati", default="")
    a = ap.parse_args(argv)
    from ricerca_normattiva.grafo_esporta import carica

    try:
        esegui(list(carica(a.storici)), a.out, a.dichiarati)
    except SystemExit as e:
        print(e)
        sys.exit(USCITA_K)


if __name__ == "__main__":
    main()
