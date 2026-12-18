"""Reading of class G acts: versions prepared per act and processed from a shared queue."""

import argparse
import json
import os
import resource
import shutil
import sys
import time

from ricerca_normattiva import reading as P


def righe(c):
    return P.leggi_campione(c)


def cmd_prepara(a):
    r = righe(a.campione)[a.indice]
    K = "%s/grandi/%s" % (a.dir, P.chiave_atto(r))
    if os.path.exists(K + "/res0.json"):
        print("gia' preparato", K)
        return
    t0 = time.time()
    res, ctx = P.prepara_atto(r, a.dir, a.limite)
    shutil.rmtree(K, ignore_errors=True)
    os.makedirs(K + "/esiti")
    res["maxrss_kb_prepara"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    if ctx is not None:
        json.dump(ctx, open(K + "/contesto.json.tmp", "w"), ensure_ascii=False)
        os.replace(K + "/contesto.json.tmp", K + "/contesto.json")
    json.dump(res, open(K + "/res0.json.tmp", "w"), ensure_ascii=False)
    os.replace(K + "/res0.json.tmp", K + "/res0.json")
    print(
        P.chiave_atto(r),
        "versioni",
        res.get("n_versioni"),
        "rc_d1",
        res.get("rc_d1"),
        "secondi",
        round(time.time() - t0),
        flush=True,
    )


def _disponibili(a, ctxs):
    out, non_pronti = [], 0
    for r in righe(a.campione):
        K = "%s/grandi/%s" % (a.dir, P.chiave_atto(r))
        if not os.path.exists(K + "/res0.json"):
            non_pronti += 1
            continue
        if not os.path.exists(K + "/contesto.json"):
            continue
        if K not in ctxs:
            ctxs[K] = json.load(open(K + "/contesto.json"))
        ctx = ctxs[K]
        for j, v in enumerate(ctx["ver"]):
            if os.path.exists("%s/esiti/V%d.json" % (K, j)):
                continue
            try:
                peso = os.path.getsize("%s/akn/%s_%s.xml" % (ctx["L"], ctx["codice"], v["R"])) * (j + 1) ** 0.5
            except OSError:
                peso = 0
            out.append((peso, K, j))
    out.sort(reverse=True)
    return out, non_pronti


def cmd_lavora(a):
    t0 = time.time()
    ctxs = {}
    fatte = 0
    while time.time() - t0 < a.fino:
        disp, non_pronti = _disponibili(a, ctxs)
        presa = None
        for _, K, j in disp:
            d = "%s/presi" % K
            os.makedirs(d, exist_ok=True)
            try:
                os.mkdir("%s/V%d" % (d, j))
            except FileExistsError:
                continue
            presa = (K, j)
            break
        if presa is None:
            if non_pronti:
                time.sleep(60)
                continue
            break
        K, j = presa
        ctx = ctxs[K]
        errori = []

        def dopo(jj, out):
            from ricerca_normattiva import storicizza as S

            try:
                S.raccogli_versione(ctx, jj, out)
            except Exception as ex:
                errori.append("V%d: %s: %s" % (jj, type(ex).__name__, str(ex)[:200]))

        resto = a.limite_versione
        e, imp = P.costruisci_versione(ctx, j, resto, None, dopo)
        p = "%s/esiti/V%d.json" % (K, j)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(
                {
                    "esito": e,
                    "impronte": imp,
                    "errori_storico": errori,
                    "nodo": os.uname().nodename,
                    "etichetta": a.etichetta,
                    "maxrss_kb_figli": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                },
                f,
                ensure_ascii=False,
            )
        os.replace(p + ".tmp", p)
        fatte += 1
        print(
            "%s V%d %s %.0fs" % (os.path.basename(K), j, "ok" if e.get("verde") else "failed", e.get("secondi", 0)),
            flush=True,
        )
    print("fine lavoratore: versioni fatte %d, %.0f s" % (fatte, time.time() - t0), flush=True)


def cmd_pulisci(a):
    n = 0
    for r in righe(a.campione):
        K = "%s/grandi/%s" % (a.dir, P.chiave_atto(r))
        d = K + "/presi"
        if not os.path.isdir(d):
            continue
        for v in os.listdir(d):
            if not os.path.exists("%s/esiti/%s.json" % (K, v)):
                os.rmdir("%s/%s" % (d, v))
                n += 1
    print("prese senza esito tolte:", n)


def cmd_riunisci(a):
    os.makedirs(a.dir + "/atti", exist_ok=True)
    for r in righe(a.campione):
        K = "%s/grandi/%s" % (a.dir, P.chiave_atto(r))
        out = "%s/atti/%s.json" % (a.dir, P.chiave_atto(r))
        if not os.path.exists(K + "/res0.json"):
            print(P.chiave_atto(r), "non preparato", flush=True)
            continue
        res = json.load(open(K + "/res0.json"))
        if not os.path.exists(K + "/contesto.json"):
            res["spezzato"] = {"versioni": 0, "mancanti": 0}
        else:
            ctx = json.load(open(K + "/contesto.json"))
            esiti, err, rss = [], [], 0
            for j in range(len(ctx["ver"])):
                p = "%s/esiti/V%d.json" % (K, j)
                if os.path.exists(p):
                    x = json.load(open(p))
                    esiti.append((x["esito"], x["impronte"]))
                    err += x.get("errori_storico") or []
                    rss = max(rss, x.get("maxrss_kb_figli") or 0)
                else:
                    esiti.append(None)
            res = P.riunisci_atto(res, ctx, esiti)
            res["secondi_atto"] = round((res.get("secondi_d1") or 0) + res.get("secondi_costruzione", 0), 2)
            res["spezzato"] = {
                "versioni": len(ctx["ver"]),
                "mancanti": sum(1 for x in esiti if x is None),
                "maxrss_kb_figli": rss,
            }
            if err:
                ctx["errori_storico"] = err
            ctx["D"] = a.dir
            P._gancio_atto(res, ctx)
        with open(out + ".tmp", "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False)
        os.replace(out + ".tmp", out)
        print(P.chiave_atto(r), "ok" if res.get("verde") else "failed", res.get("spezzato"), flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    s = ap.add_subparsers(dest="cmd", required=True)
    for n in ("prepara", "lavora", "riunisci", "pulisci"):
        p = s.add_parser(n)
        p.add_argument("--campione", required=True)
        p.add_argument("--dir", required=True)
        if n == "prepara":
            p.add_argument("--indice", type=int, required=True)
            p.add_argument("--limite", type=int, default=25000)
        if n == "lavora":
            p.add_argument("--etichetta", required=True)
            p.add_argument("--fino", type=int, default=24000)
            p.add_argument("--limite-versione", dest="limite_versione", type=int, default=5400)
    a = ap.parse_args(argv)
    {"prepara": cmd_prepara, "lavora": cmd_lavora, "riunisci": cmd_riunisci, "pulisci": cmd_pulisci}[a.cmd](a)


if __name__ == "__main__":
    main()
