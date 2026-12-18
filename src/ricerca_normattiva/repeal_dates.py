"""Repeal date of every placeholder, computed offline by comparing consecutive versions."""

import argparse
import json
import os
import pickle
import re
import sys
import time
from datetime import datetime, timedelta

ATTO = "rd-1942-262"
CODICE = "042U0262"


def _g(s):
    return datetime.strptime(s, "%Y%m%d").date()


def giorno_dopo(s):
    return (_g(s) + timedelta(days=1)).strftime("%Y%m%d")


def giorno_prima(s):
    return (_g(s) - timedelta(days=1)).strftime("%Y%m%d")


def compatta(doc):
    from parser import vigenza as V
    from parser.schema import itera

    nodi = {}
    for n, _, _ in itera(doc):
        rub = n.get("rubrica")
        celle = tuple(c for r in (n.get("celle") or []) for c in r)
        cont = bool(n["tipo"] in V.CONTENITORI and rub and V._rx("contenitore").search(rub))
        nodi[n["id"]] = (
            n["tipo"],
            V.intero(n),
            bool(V._testi(n)) or bool(rub),
            rub,
            n.get("testo"),
            celle,
            tuple(f["id"] for f in n.get("figli") or []),
            cont,
        )
    voci = V.trova(doc["partizioni"] + doc["allegati"])
    return {
        "nodi": nodi,
        "voci": voci,
        "cnr": sorted(doc["_interno"].get("contenuto_non_riprodotto") or []),
        "data_espressione": doc["sorgente"]["data_espressione"],
    }


def _testi_sotto(nodi, nid):
    t = nodi[nid]
    out = [x for x in (t[4], t[3]) if x] + [c for c in t[5]]
    for f in t[6]:
        out += _testi_sotto(nodi, f)
    return out


def stato_nodo(t, voce):
    if t is None:
        return "assente"
    if voce["tipo"] == "partizione":
        if t[1]:
            return "segnaposto"
        return "testo" if t[2] else "assente"
    if voce["tipo"] == "contenitore":
        return "segnaposto" if t[7] else "testo"
    fr = voce["frammento"]
    presente = fr in (t[4] or "") or fr in (t[3] or "") or any(fr in c for c in t[5])
    return "segnaposto" if presente else "testo"


def stato_versione(idx, voce):
    nodi = idx["nodi"]
    if voce["tipo"] == "frammento" and re.search(r"/nov-\d+$", voce["id"]):
        pid = re.sub(r"/nov-\d+$", "", voce["id"])
        if pid not in nodi:
            return "assente"
        return "segnaposto" if any(voce["frammento"] in t for t in _testi_sotto(nodi, pid)) else "testo"
    t = nodi.get(voce["id"])
    s = stato_nodo(t, voce)
    if s == "assente" and t is not None and voce["id"] in idx["cnr"]:
        return "testo"
    return s


def chiave(voce):
    return voce["id"] + ("#" + voce["frammento"] if voce["tipo"] == "frammento" else "")


def risali_voce(voce, f, versioni, indici, abrogato_da, testo_voce):
    if stato_versione(indici(f), voce) != "segnaposto":
        return {"esito": "segnaposto assente alla data di partenza %s" % versioni[f]["R"]}
    h = f
    while h > 0 and stato_versione(indici(h - 1), voce) == "segnaposto":
        h -= 1
    if h == 0:
        return {"esito": "verifica fallita: segnaposto gia' nella versione originale"}
    d = versioni[h]["inizio"]
    prec = versioni[h - 1]["R"]
    if giorno_dopo(prec) != d:
        return {"esito": "versioni non contigue: V%d finisce il %s, V%d comincia il %s" % (h - 1, prec, h, d)}
    s_prec = stato_versione(indici(h - 1), voce)
    esito = {
        "data": d,
        "vigenza_prec": prec,
        "stato_prec": s_prec,
        "stato_d": "segnaposto",
        "sonde": f - h + 2,
        "versione_d": h,
        "versione_prec": h - 1,
    }
    if s_prec == "assente" and voce["tipo"] == "frammento":
        esito.update(
            esito="ok",
            nota="a D-1 la partizione non c'e': data della prima versione con la dicitura",
            abrogato_da=abrogato_da(voce["frammento"]),
            espressione_d=versioni[h]["espressione"],
        )
        return esito
    if s_prec == "assente":
        t = next((j for j in range(h - 1, -1, -1) if stato_versione(indici(j), voce) == "testo"), None)
        if t is None:
            esito["esito"] = "verifica fallita: a D %s, a D-1 %s" % ("segnaposto", s_prec)
            return esito
        d_seg = d
        d = giorno_dopo(versioni[t]["R"])
        prec = versioni[t]["R"]
        esito.update(
            data=d,
            vigenza_prec=prec,
            stato_prec="testo",
            versione_d=t + 1,
            versione_prec=t,
            nota="partizione assente dal %s; segnaposto dal %s" % (d, d_seg),
        )
        esito["espressione_prec"] = versioni[t]["espressione"]
        esito["abrogato_da"] = abrogato_da(testo_voce(indici(h), voce))
        esito["esito"] = "ok"
        return esito
    if s_prec != "testo":
        esito["esito"] = "verifica fallita: a D segnaposto, a D-1 %s" % s_prec
        return esito
    esito["espressione_prec"] = versioni[h - 1]["espressione"]
    esito["espressione_d"] = versioni[h]["espressione"]
    esito["abrogato_da"] = abrogato_da(testo_voce(indici(h), voce))
    esito["esito"] = "ok"
    return esito


def testo_voce(idx, voce):
    t = idx["nodi"].get(voce["id"])
    if t is None:
        return ""
    if voce["tipo"] == "contenitore":
        return t[3] or ""
    if voce["tipo"] == "frammento":
        return voce["frammento"]
    return " ".join(_testi_nodo(idx["nodi"], voce["id"]))


def _testi_nodo(nodi, nid):
    t = nodi[nid]
    out = [t[4]] if t[4] else []
    out += [c for c in t[5] if c.strip()]
    for f in t[6]:
        out += _testi_nodo(nodi, f)
    return out


def risali_versione(k, versioni, indici, abrogato_da):
    out = {}
    da_fare = [(v, k) for v in indici(k)["voci"]]
    while da_fare:
        voce, f = da_fare.pop(0)
        kk = chiave(voce)
        if kk in out:
            continue
        esito = risali_voce(voce, f, versioni, indici, abrogato_da, testo_voce)
        out[kk] = dict(voce, fino_a=versioni[f]["R"], **esito)
        if esito.get("esito") == "ok" and voce["tipo"] == "partizione":
            j = esito["versione_prec"]
            pid = voce["id"]
            da_fare += [(v, j) for v in indici(j)["voci"] if v["id"] == pid or v["id"].startswith(pid + "/")]
    return {
        "atto": ATTO,
        "corrente": versioni[k]["R"],
        "eventi": k + 1,
        "voci": out,
        "completezza_versioni_prec": {},
        "generato_da": "ricerca_normattiva.d1_offline (confronto di versioni consecutive del portale, senza rete)",
    }


def carica_versioni(b2):
    ver = json.load(open(b2 + "/versioni.json"))["versioni"]
    out = []
    for r in ver:
        v = r["vigenza_nome"]
        out.append(
            {
                "V": r["V"],
                "R": r["cache_R"],
                "inizio": v.replace("-", "") if v else None,
                "espressione": v if v else r["data_espressione"],
            }
        )
    return out


def cmd_indice(a):
    from parser import vigenza as V
    from parser.lettori import atto_da_registro
    from parser.lettori.akn import LettoreAKN
    from parser.normattiva import Fonte

    ver = carica_versioni(a.b2)
    fonte = Fonte(rete=False)
    atto = atto_da_registro(ATTO)
    os.makedirs(a.b2 + "/lavoro/d1_indici", exist_ok=True)
    for j in range(a.da, min(a.a, len(ver) - 1) + 1):
        p = "%s/lavoro/d1_indici/V%d.pkl" % (a.b2, j)
        if os.path.exists(p):
            continue
        t0 = time.time()
        d = LettoreAKN(atto, fonte, vigenza=ver[j]["R"], grezzo=True).leggi()
        c = compatta(d)
        pickle.dump(c, open(p + ".tmp", "wb"), protocol=4)
        os.replace(p + ".tmp", p)
        print("V%d nodi=%d voci=%d %.0fs" % (j, len(c["nodi"]), len(c["voci"]), time.time() - t0), flush=True)


def cmd_d1(a):
    from parser import vigenza as V

    ver = carica_versioni(a.b2)
    pool = {}

    def interna(x):
        if isinstance(x, str):
            return pool.setdefault(x, x)
        if isinstance(x, tuple):
            return tuple(interna(y) for y in x)
        return x

    cache = {}

    def indici(j):
        if j not in cache:
            c = pickle.load(open("%s/lavoro/d1_indici/V%d.pkl" % (a.b2, j), "rb"))
            c["nodi"] = {k: interna(t) for k, t in c["nodi"].items()}
            cache[j] = c
        return cache[j]

    os.makedirs(a.b2 + "/lavoro/d1", exist_ok=True)
    riep = []
    for k in range(max(a.da, 1), min(a.a, len(ver) - 1) + 1):
        t0 = time.time()
        ris = risali_versione(k, ver, indici, V.abrogato_da)
        json.dump(ris, open("%s/lavoro/d1/V%d_d1.json" % (a.b2, k), "w"), ensure_ascii=False, indent=1)
        esiti = [v.get("esito") for v in ris["voci"].values()]
        riep.append((k, len(esiti), esiti.count("ok")))
        print("V%d voci=%d ok=%d %.1fs" % (k, len(esiti), esiti.count("ok"), time.time() - t0), flush=True)
    with open(a.b2 + "/lavoro/d1/riepilogo.tsv", "w") as f:
        f.write("V\tvoci\tok\n")
        for r in riep:
            f.write("%d\t%d\t%d\n" % r)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["indice", "d1"])
    ap.add_argument("--b2", required=True)
    ap.add_argument("--da", type=int, default=0)
    ap.add_argument("--a", type=int, default=10**6)
    a = ap.parse_args(argv)
    {"indice": cmd_indice, "d1": cmd_d1}[a.cmd](a)


if __name__ == "__main__":
    main()
