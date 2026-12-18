"""Per-act table, failure causes and weighted estimates from the outcomes of a reading."""

import argparse
import collections
import csv
import glob
import json
import math
import random
import re

SEME_BOOT = 20261101
N_BOOT = 5000
RX_NUM = re.compile(r"\d+")


def norma(s):
    s = re.sub(r"«[^»]*»", "«…»", str(s))
    s = re.sub(r"'[^']*'", "'…'", s)
    return RX_NUM.sub("N", s)[:150]


def classe_perdite(pp):
    t = " ".join(pp)
    if re.search(r"all:[^:«]*-\s*art", t, re.I):
        return "attachment per articolo con un nome che il profilo non riconosce («Convenzione - art. 1»)"
    if "attachment_non_lett" in t:
        return "attachment non letto (nome non riconosciuto: Tabelle, Tariffa, Elenchi, testi stranieri...)"
    if re.search(r"(^|\s)all:", t):
        return "testo perso dentro un allegato"
    if "body" in t:
        return "testo perso nel corpo dell'atto"
    return "altro"


def cause_atto(d):
    out = collections.OrderedDict()
    if d.get("causa_lavoro"):
        out["lavoro: " + norma(d["causa_lavoro"])] = d["causa_lavoro"]
    if d.get("rc_d1"):
        r = [x for x in (d.get("errore_d1") or "").strip().split("\n") if x.strip()]
        out["_d1: " + norma(r[-1] if r else d["rc_d1"])] = (r[-1] if r else str(d["rc_d1"]))[:200]
    for v in d.get("versioni", []):
        if v.get("verde"):
            continue
        if v.get("errore"):
            tr = v.get("traccia") or []
            dove = re.sub(r'^File ".*/src/([^"]+)", line (\d+), in (.*)$', r"\1:\2 \3", tr[-1]) if tr else ""
            k = "errore: %s [%s]" % (norma(v["errore"]), re.sub(r":\d+ ", " ", dove))
            if "id dei punti duplicati" in v["errore"]:
                k = "errore: id dei punti di un allegato duplicati, senza correzione dichiarata [parser/punti_allegati.py]"
            elif "novella non chiusa" in v["errore"]:
                k = "errore: novella non chiusa alla fine della partizione [parser/struttura.py]"
            elif "preambolo_alla_data" in dove and "NoneType" in v["errore"]:
                k = "errore: atto abrogato per intero senza data, preambolo vuoto [parser/vigenza.py preambolo_alla_data]"
            elif "date di abrogazione non in cache" in v["errore"]:
                k = "errore: _d1 assente perche' fallito prima [parser/vigenza.py applica]"
            out.setdefault(k, "V%s %s %s" % (v.get("V"), v["errore"][:200], dove))
        if v.get("schema"):
            es = (v.get("schema_esempi") or [""])[0]
            out.setdefault("schema: " + norma(es), "V%s %s" % (v.get("V"), es[:200]))
        if v.get("persi"):
            out.setdefault(
                "completezza: " + classe_perdite(v.get("perdite") or []),
                "V%s persi %s: %s" % (v.get("V"), v["persi"], (v.get("perdite") or [""])[0][:200]),
            )
        for c in v.get("classi_viol") or {}:
            out.setdefault("gate di voce: " + c, "V%s %s" % (v.get("V"), (v.get("viol_esempi") or [""])[0][:120]))
    if not out:
        out["altro"] = json.dumps({k: d.get(k) for k in ("rc_d1",)})
    return out


def ic_strato(righe, f):
    per = collections.defaultdict(list)
    for r in righe:
        per[r["strato"]].append(r)
    tot, var = 0.0, 0.0
    for h, v in per.items():
        N = v[0]["N_strato"]
        n = len(v)
        y = [f(x) for x in v]
        m = sum(y) / n
        tot += N * m
        if n > 1:
            s2 = sum((a - m) ** 2 for a in y) / (n - 1)
            var += N * N * (1 - n / N) * s2 / n
    se = math.sqrt(var)
    return tot, se, tot - 1.96 * se, tot + 1.96 * se


def boot(righe, fun, n=N_BOOT, seme=SEME_BOOT):
    per = collections.defaultdict(list)
    for r in righe:
        per[r["strato"]].append(r)
    rnd = random.Random(seme)
    es = []
    for _ in range(n):
        c = []
        for h, v in per.items():
            N, k = v[0]["N_strato"], len(v)
            if k == 1 or k >= N:
                c += [(x, N / k) for x in v]
                continue
            q = [rnd.choice(v) for _ in range(k - 1)]
            w = N / (k - 1)
            c += [(x, w) for x in q]
        es.append(fun(c))
    es.sort()
    return es[int(0.025 * n)], es[int(0.975 * n)]


def ols(X, y):
    p = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) for j in range(p)] + [sum(r[i] * t for r, t in zip(X, y))] for i in range(p)]
    for i in range(p):
        k = max(range(i, p), key=lambda z: abs(A[z][i]))
        A[i], A[k] = A[k], A[i]
        for j in range(p):
            if j != i:
                c = A[j][i] / A[i][i]
                A[j] = [a - c * b for a, b in zip(A[j], A[i])]
    return [A[i][p] / A[i][i] for i in range(p)]


COORD_CC_SECONDI = (4205.36, 52118.0)
SOGLIA_RANGO = 1000


def potenza(pts):
    q = [(math.log(x), math.log(y)) for x, y in pts if y > 0 and x > 0]
    co = ols([[1.0, a] for a, _ in q], [b for _, b in q])
    return co[0], co[1]


def classi_dimensione(righe, coda, fr):
    ord_ = sorted((int(x["bytes_xml"]) for x in fr), reverse=True)
    soglia = ord_[SOGLIA_RANGO - 1]
    N_resto = len(ord_) - SOGLIA_RANGO
    resto = [r for r in righe if r["bytes_zip"] < soglia]
    grandi_campione = [r for r in righe if r["bytes_zip"] >= soglia]
    fatt = N_resto / sum(r["peso"] for r in resto)
    out = {
        "soglia_bytes": soglia,
        "bytes_primi": sum(ord_[:SOGLIA_RANGO]),
        "n_campione_primi": len(grandi_campione),
        "n_resto": len(resto),
        "fattore_pesi_resto": fatt,
    }

    def senza_errori_r(r):
        return not any(v.get("errore") for v in r["d"].get("versioni", [])) and not r["d"].get("rc_d1")

    pti = {}
    for v in ("secondi", "bytes_uscita", "nodi", "archi"):
        pti[v] = [(r["bytes_zip"] / 1e6, r[v]) for r in righe if r["bytes_zip"] / 1e6 >= 1 and senza_errori_r(r)]
        pti[v] += [
            (c["bytes_zip"] / 1e6, c[v] or 0)
            for c in coda
            if c["bytes_zip"] / 1e6 >= 1 and not any("errore" in x or "_d1" in x for x in c["cause"])
        ]
    pti["secondi"].append(COORD_CC_SECONDI)
    rnd = random.Random(SEME_BOOT)
    mb = [b / 1e6 for b in ord_[:SOGLIA_RANGO]]
    for v in ("secondi", "bytes_uscita", "nodi", "archi"):
        t_resto = sum(r["peso"] * fatt * r[v] for r in resto)
        lo_r, hi_r = boot(resto, lambda c: sum(w * x[v] for x, w in c) * fatt)
        a, b = potenza(pti[v])
        t_primi = sum(math.exp(a) * m**b for m in mb)
        rep = []
        for _ in range(1000):
            q = [rnd.choice(pti[v]) for _ in pti[v]]
            try:
                aa, bb = potenza(q)
                rep.append(sum(math.exp(aa) * m**bb for m in mb))
            except ZeroDivisionError:
                pass
        rep.sort()
        lo_p, hi_p = rep[int(0.025 * len(rep))], rep[int(0.975 * len(rep))]
        out[v] = {
            "resto": t_resto,
            "resto_ic95": [lo_r, hi_r],
            "primi_1000": t_primi,
            "primi_ic95": [lo_p, hi_p],
            "esponente": b,
            "c": math.exp(a),
            "punti": len(pti[v]),
            "totale": t_resto + t_primi,
            "totale_ic95_somma_estremi": [lo_r + lo_p, hi_r + hi_p],
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--frame", required=True)
    ap.add_argument("--tsv", required=True)
    ap.add_argument("--cause", required=True)
    ap.add_argument("--stime", required=True)
    a = ap.parse_args()
    D = a.dir
    cam = {}
    with open(D + "/campione_500.tsv", encoding="utf-8") as f:
        for r in csv.DictReader((x for x in f if not x.startswith("#")), delimiter="\t"):
            cam["%s_%s_%s" % (r["tipo"], r["anno"], r["codice"])] = r
    righe = []
    for p in sorted(glob.glob(D + "/atti/*.json")):
        d = json.load(open(p, encoding="utf-8"))
        k = p.rsplit("/", 1)[1][:-5]
        c = cam[k]
        g = d.get("grafo") or {}
        vers = d.get("versioni", [])
        righe.append(
            {
                "chiave": k,
                "d": d,
                "strato": c["strato"],
                "N_strato": int(c["N_strato"]),
                "n_strato": int(c["n_strato"]),
                "peso": float(c["peso"]),
                "tipo": c["tipo"],
                "decennio": int(c["decennio"]),
                "ok": int(bool(d.get("verde"))),
                "ok_ultima": int(bool(d.get("verde_ultima"))),
                "secondi": float(d.get("secondi_atto") or 0),
                "versioni": len(vers),
                "bytes_zip": int(c["bytes_xml"]),
                "bytes_xml": int(d.get("bytes_xml") or 0),
                "bytes_uscita": int(d.get("bytes_uscita") or 0),
                "nodi": int(g.get("nodi") or 0),
                "archi": int(g.get("archi") or 0),
                "partizioni": int(g.get("partizioni") or 0),
                "versioni_grafo": int(g.get("versioni_grafo") or 0),
                "ref": int(d.get("ref_ultima") or 0),
                "versioni_verdi": sum(1 for v in vers if v.get("verde")),
                "profilo": d.get("profilo") or "",
                "nodo": d.get("nodo", ""),
            }
        )
    assert len(righe) == len(cam), (len(righe), len(cam))
    tot_w = sum(r["peso"] for r in righe)
    cause = collections.defaultdict(lambda: {"atti": 0, "peso": 0.0, "esempi": []})
    prime = collections.defaultdict(lambda: {"atti": 0, "peso": 0.0})
    for r in righe:
        r["cause"] = []
        if r["ok"]:
            continue
        cc = cause_atto(r["d"])
        r["cause"] = list(cc)
        for j, (k, det) in enumerate(cc.items()):
            cause[k]["atti"] += 1
            cause[k]["peso"] += r["peso"]
            if len(cause[k]["esempi"]) < 3:
                cause[k]["esempi"].append("%s (%s)" % (r["d"].get("id") or r["chiave"], det))
        p0 = next(iter(cc))
        prime[p0]["atti"] += 1
        prime[p0]["peso"] += r["peso"]
    with open(a.cause, "w", encoding="utf-8", newline="\n") as f:
        f.write(
            "causa\tatti_campione\tatti_stimati_catalogo\tquota_catalogo\tcome_prima_causa_atti\tcome_prima_causa_stima"
            "ti\tesempi\n"
        )
        for k, v in sorted(cause.items(), key=lambda x: -x[1]["peso"]):
            f.write(
                "\t".join(
                    [
                        k,
                        str(v["atti"]),
                        "%.0f" % v["peso"],
                        "%.4f" % (v["peso"] / tot_w),
                        str(prime[k]["atti"]),
                        "%.0f" % prime[k]["peso"],
                        " | ".join(x.replace("\t", " ").replace("\n", " ") for x in v["esempi"]),
                    ]
                )
                + "\n"
            )
    colonne = [
        "chiave",
        "id",
        "tipo",
        "decennio",
        "strato",
        "peso",
        "ok",
        "ok_ultima",
        "versioni",
        "versioni_verdi",
        "secondi",
        "bytes_xml",
        "bytes_uscita",
        "partizioni",
        "versioni_grafo",
        "nodi",
        "archi",
        "ref",
        "profilo",
        "nodo",
        "cause",
    ]
    with open(a.tsv, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(colonne) + "\n")
        for r in righe:
            x = dict(r, id=r["d"].get("id", ""), cause=" ; ".join(r["cause"]).replace("\t", " "))
            f.write("\t".join(str(x[c]) for c in colonne) + "\n")
    fr = list(csv.DictReader(open(a.frame, encoding="utf-8"), delimiter="\t"))
    N = len(fr)
    B_cens = sum(int(x["bytes_xml"]) for x in fr)
    V_cens = sum(int(x["n_versioni"]) for x in fr)
    st = {
        "N_catalogo": N,
        "versioni_catalogo": V_cens,
        "bytes_zip_xml_catalogo": B_cens,
        "n": len(righe),
        "strati": len({r["strato"] for r in righe}),
    }
    variabili = [
        "ok",
        "ok_ultima",
        "secondi",
        "versioni",
        "bytes_zip",
        "bytes_uscita",
        "nodi",
        "archi",
        "partizioni",
        "versioni_grafo",
        "ref",
    ]
    tot = {}
    for v in variabili:
        t, se, lo, hi = ic_strato(righe, lambda r: r[v])
        bl, bh = boot(righe, lambda c: sum(w * x[v] for x, w in c))
        tot[v] = {
            "totale": t,
            "se": se,
            "ic95_normale": [lo, hi],
            "ic95_bootstrap": [bl, bh],
            "media_per_atto": t / N,
            "media_grezza": sum(r[v] for r in righe) / len(righe),
            "mediana_grezza": sorted(r[v] for r in righe)[len(righe) // 2],
            "massimo": max(r[v] for r in righe),
        }
    st["totali"] = tot
    for v in ("secondi", "bytes_uscita", "nodi", "archi"):
        fn = lambda c: sum(w * x[v] for x, w in c) / sum(w * x["bytes_zip"] for x, w in c) * B_cens
        rr = tot[v]["totale"] / tot["bytes_zip"]["totale"] * B_cens
        st.setdefault("rapporto_sui_byte", {})[v] = {"stima": rr, "ic95_bootstrap": list(boot(righe, fn))}
        fn2 = lambda c: sum(w * x[v] for x, w in c) / sum(w * x["versioni"] for x, w in c) * V_cens
        rr2 = tot[v]["totale"] / tot["versioni"]["totale"] * V_cens
        st.setdefault("rapporto_sulle_versioni", {})[v] = {"stima": rr2, "ic95_bootstrap": list(boot(righe, fn2))}
    coda = []
    for p in sorted(glob.glob(D + "/coda/atti/*.json")):
        d = json.load(open(p, encoding="utf-8"))
        g = d.get("grafo") or {}
        coda.append(
            {
                "chiave": p.rsplit("/", 1)[1][:-5],
                "id": d.get("id"),
                "versioni": d.get("n_versioni"),
                "fatte": sum(1 for v in d.get("versioni", []) if v.get("rc") != -9),
                "verdi": sum(1 for v in d.get("versioni", []) if v.get("verde")),
                "ok": d.get("verde"),
                "secondi": d.get("secondi_atto"),
                "bytes_zip": d.get("bytes_xml_zip"),
                "nodi": g.get("nodi"),
                "archi": g.get("archi"),
                "bytes_uscita": d.get("bytes_uscita"),
                "profilo": d.get("profilo"),
                "cause": list(cause_atto(d)) if not d.get("verde") else [],
            }
        )
    st["coda"] = coda
    pts = [
        (r["versioni"], r["bytes_zip"] / 1e6, r["secondi"], r["nodi"], r["archi"], r["bytes_uscita"])
        for r in righe
        if r["versioni"]
    ]
    pts += [
        (c["versioni"], c["bytes_zip"] / 1e6, c["secondi"], c["nodi"] or 0, c["archi"] or 0, c["bytes_uscita"] or 0)
        for c in coda
        if c["versioni"] and c["fatte"] == c["versioni"]
    ]
    mod = {}
    for nome, idx in (("secondi", 2), ("nodi", 3), ("archi", 4), ("bytes_uscita", 5)):
        X = [[p[0], p[1]] for p in pts]
        y = [p[idx] for p in pts]
        co = ols(X, y)
        cens = sum(co[0] * int(x["n_versioni"]) + co[1] * int(x["bytes_xml"]) / 1e6 for x in fr)
        pred_cc = co[0] * 348 + co[1] * 4205.36
        mod[nome] = {
            "a_per_versione": co[0],
            "b_per_MB": co[1],
            "totale_catalogo": cens,
            "previsto_codice_civile": pred_cc,
        }
    st["modello"] = mod
    st["modello_punti"] = len(pts)
    for chiave, nome in (("tipo", "per_tipo"), ("decennio", "per_decennio")):
        gr = collections.defaultdict(list)
        for r in righe:
            gr[r[chiave]].append(r)
        out = {}
        for k, v in sorted(gr.items()):
            w = sum(x["peso"] for x in v)
            out[str(k)] = {
                "n": len(v),
                "N_stimato": w,
                "quota_verdi": sum(x["peso"] * x["ok"] for x in v) / w,
                "quota_verdi_ultima": sum(x["peso"] * x["ok_ultima"] for x in v) / w,
                "secondi_medi": sum(x["peso"] * x["secondi"] for x in v) / w,
            }
        st[nome] = out
    st["classi_dimensione"] = classi_dimensione(righe, coda, fr)
    vv = sum(r["peso"] * r["versioni_verdi"] for r in righe) / sum(r["peso"] * r["versioni"] for r in righe)
    st["quota_versioni_verdi"] = {
        "stima": vv,
        "ic95_bootstrap": list(
            boot(righe, lambda c: sum(w * x["versioni_verdi"] for x, w in c) / sum(w * x["versioni"] for x, w in c))
        ),
    }
    tempi = sorted(r["secondi"] for r in righe)
    st["secondi_quantili"] = {q: tempi[min(len(tempi) - 1, int(float(q) * len(tempi)))] for q in ("0.5", "0.9", "0.99")}
    st["secondi_somma_campione"] = sum(tempi)
    st["profilo_nel_campione"] = sum(1 for r in righe if r["profilo"])
    st["per_nodo"] = dict(collections.Counter(r["nodo"] for r in righe))
    with open(a.stime, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    print(
        "verdi campione grezzi",
        sum(r["ok"] for r in righe),
        "su",
        len(righe),
        "ultima",
        sum(r["ok_ultima"] for r in righe),
    )
    print(
        "verdi stima",
        tot["ok"]["totale"] / N,
        tot["ok"]["ic95_bootstrap"][0] / N,
        tot["ok"]["ic95_bootstrap"][1] / N,
    )
    for k, v in sorted(cause.items(), key=lambda x: -x[1]["peso"])[:40]:
        print(v["atti"], round(v["peso"] / tot_w, 4), k, "::", v["esempi"][0][:220])


if __name__ == "__main__":
    main()
