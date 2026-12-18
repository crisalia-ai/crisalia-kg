"""Reads acts at scale from the zip files and writes one history per act."""

import argparse
import base64
import collections
import csv
import hashlib
import json
import os
import pickle
import random
import re
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timedelta

SEME = 20261101
N_CAMPIONE = 500
ULTIMO_R = "20261031"
LIMITE_ATTO_S = 7200
RX_VERS = re.compile(r"_(?:ORIGINALE|VIGENZA_(\d{4}-\d{2}-\d{2}))_V(\d+)\.xml$")
RX_NOME_ART = re.compile(r'<doc\b[^>]*\bname="[^"]*-art\.\s*\S', re.I)
TIPI = {
    "REGIO DECRETO": ("rd", "R.D."),
    "DECRETO DEL PRESIDENTE DELLA REPUBBLICA": ("dpr", "D.P.R."),
    "LEGGE": ("legge", "L."),
    "REGIO DECRETO-LEGGE": ("rdl", "R.D.L."),
    "DECRETO LUOGOTENENZIALE": ("dluog", "D.Lgt."),
    "DECRETO-LEGGE": ("dl", "D.L."),
    "DECRETO LEGISLATIVO": ("dlgs", "D.Lgs."),
    "DECRETO": ("dec", "Decreto"),
    "DECRETO LEGISLATIVO DEL CAPO PROVVISORIO DELLO STATO": ("dlcps", "D.Lgs.C.P.S."),
    "DECRETO-LEGGE LUOGOTENENZIALE": ("dllgt", "D.L.Lgt."),
    "DECRETO DEL CAPO PROVVISORIO DELLO STATO": ("dcps", "D.C.P.S."),
    "DECRETO LEGISLATIVO LUOGOTENENZIALE": ("dlgslgt", "D.Lgs.Lgt."),
    "DECRETO MINISTERIALE": ("dm", "D.M."),
    "DECRETO DEL PRESIDENTE DEL CONSIGLIO DEI MINISTRI": ("dpcm", "D.P.C.M."),
    "LEGGE COSTITUZIONALE": ("lcost", "L. cost."),
    "DECRETO DEL DUCE DEL FASCISMO, CAPO DEL GOVERNO": ("ddfcg", "D.D.F.C.G."),
    "ORDINANZA": ("ord", "Ordinanza"),
    "DECRETO DEL CAPO DEL GOVERNO": ("dcg", "D.C.G."),
    "REGIO DECRETO LEGISLATIVO": ("rdlgs", "R.D.Lgs."),
    "DECRETO LEGISLATIVO PRESIDENZIALE": ("dlgspres", "D.Lgs.Pres."),
    "DELIBERAZIONE": ("delib", "Deliberazione"),
    "DECRETO REALE": ("dreale", "D. reale"),
    "DECRETO PRESIDENZIALE": ("dpres", "D. pres."),
    "DECRETO DEL DUCE": ("dduce", "D. del Duce"),
    "DECRETO DEL CAPO DEL GOVERNO, PRIMO MINISTRO SEGRETARIO DI STATO": ("dcgpm", "D.C.G.P.M."),
    "DETERMINAZIONE DEL COMMISSARIO PER LE FINANZE": ("dcf", "Det. Comm. Finanze"),
    "DETERMINAZIONE DEL COMMISSARIO PER LA PRODUZIONE BELLICA": ("dcpb", "Det. Comm. Prod. Bellica"),
    "DETERMINAZIONE INTERCOMMISSARIALE": ("dic", "Det. Intercommissariale"),
    "COSTITUZIONE": ("cost", "Cost."),
    "REGOLAMENTO": ("reg", "Regolamento"),
}
COLONNE_CAMPIONE = [
    "codice",
    "tipo",
    "anno",
    "decennio",
    "strato",
    "N_strato",
    "n_strato",
    "peso",
    "denominazione",
    "data_atto",
    "numero",
    "gu",
    "cartella",
    "n_versioni",
    "bytes_xml",
    "zip",
]


def strato(r):
    return "%s|%d" % (r["tipo"], int(r["decennio"]))


def assegna(N_h, n):
    tot = sum(N_h.values())
    if n >= tot:
        return dict(N_h)
    q = {h: min(2, N) for h, N in N_h.items()}
    resto = n - sum(q.values())
    if resto < 0:
        raise ValueError("%d unita' non bastano per il minimo di %d strati" % (n, len(N_h)))
    while resto > 0:
        aperti = {h: N for h, N in N_h.items() if q[h] < N}
        t = sum(aperti.values())
        ideale = {h: resto * N / t for h, N in aperti.items()}
        dati = 0
        for h in aperti:
            d = min(int(ideale[h]), N_h[h] - q[h])
            q[h] += d
            dati += d
        resto -= dati
        if dati == 0 or resto > 0:
            for h in sorted(aperti, key=lambda h: (-(ideale[h] - int(ideale[h])), h)):
                if resto == 0:
                    break
                if q[h] < N_h[h]:
                    q[h] += 1
                    resto -= 1
    return q


def estrai_campione(righe, n=N_CAMPIONE, seme=SEME):
    per = collections.defaultdict(list)
    for r in sorted(righe, key=lambda r: r["codice"] + "|" + r["cartella"]):
        per[strato(r)].append(r)
    N_h = {h: len(v) for h, v in per.items()}
    q = assegna(N_h, n)
    rnd = random.Random(seme)
    out = []
    for h in sorted(per):
        for r in rnd.sample(per[h], q[h]):
            out.append(dict(r, strato=h, N_strato=N_h[h], n_strato=q[h], peso=N_h[h] / q[h]))
    return out


def cmd_campione(a):
    righe = list(csv.DictReader(open(a.frame, encoding="utf-8"), delimiter="\t"))
    c = estrai_campione(righe, a.n, a.seme)
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        f.write(
            "# campione stratificato tipo x decennio, seme %d, n %d, da %s (%d righe)\n"
            % (a.seme, a.n, os.path.basename(a.frame), len(righe))
        )
        w = csv.DictWriter(f, COLONNE_CAMPIONE, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(c)
    print(
        "campione",
        len(c),
        "strati",
        len({r["strato"] for r in c}),
        "versioni",
        sum(int(r["n_versioni"]) for r in c),
        "bytes",
        sum(int(r["bytes_xml"]) for r in c),
    )


def chiave_atto(r):
    return "%s_%s_%s" % (r["tipo"], r["anno"], r["codice"])


def leggi_campione(p):
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader((r for r in f if not r.startswith("#")), delimiter="\t"))


def versioni_dai_nomi(nomi, gu=None, ultimo=ULTIMO_R):
    v = []
    for n in nomi:
        m = RX_VERS.search(n)
        if m:
            v.append((int(m.group(2)), m.group(1), n))
    v.sort()
    tenute, scartate = [], []
    for i, (k, d, n) in enumerate(v):
        if i + 1 < len(v) and d and v[i + 1][1] == d:
            scartate.append(n)
            continue
        tenute.append((k, d, n))
    out = []
    for i, (k, d, n) in enumerate(tenute):
        if i + 1 < len(tenute):
            R = (datetime.strptime(tenute[i + 1][1], "%Y-%m-%d").date() - timedelta(days=1)).strftime("%Y%m%d")
        else:
            R = ultimo
        out.append({"V": k, "inizio": d.replace("-", "") if d else None, "R": R, "espressione": d or gu, "nome": n})
    return out, scartate


def id_atto(tipo, anno, numero, data, riservati=()):
    if re.fullmatch(r"[1-9]\d*", numero or "") and "%s-%s-%s" % (tipo, anno, numero) not in riservati:
        return "%s-%s-%s" % (tipo, anno, numero)
    return "%s-%s-%s-%s" % (tipo, data[:4], data[4:6], data[6:8])


def decodifica(raw):
    return raw if raw.lstrip()[:1] == b"<" else base64.b64decode(raw)


def conta_grafo(versioni_nodi):
    aperte, vers, deriva, termina = {}, 0, 0, 0
    tutte = set()
    for nodi in versioni_nodi:
        tutte |= set(nodi)
        for pid, h in nodi.items():
            if pid not in aperte:
                vers += 1
            elif aperte[pid] != h:
                vers += 1
                deriva += 1
                termina += 1
        for pid in set(aperte) - set(nodi):
            termina += 1
        aperte = dict(nodi)
    ev = len(versioni_nodi)
    return {
        "partizioni": len(tutte),
        "versioni_grafo": vers,
        "eventi": ev,
        "nodi": 1 + len(tutte) + vers + ev,
        "archi": len(tutte) + 2 * vers + deriva + termina,
    }


def nodi_del_doc(doc):
    out = {}

    def giu(lst):
        for n in lst or []:
            t = json.dumps([n.get("rubrica"), n.get("testo"), n.get("celle")], ensure_ascii=False)
            out[n["id"]] = hashlib.blake2b(t.encode("utf-8"), digest_size=8).hexdigest()
            giu(n.get("figli"))

    giu(doc.get("partizioni"))
    giu(doc.get("allegati"))
    return out


RX_NUM = re.compile(r"\d+")


def esito_versione(out, idd, rc, secondi):
    r = {
        "rc": rc,
        "secondi": secondi,
        "persi": None,
        "tratti": None,
        "violazioni": None,
        "classi_viol": {},
        "errore": None,
        "schema": 0,
        "rossi_non_bloccanti": [],
        "perdite": [],
        "bytes_uscita": 0,
        "bloccato": None,
        "dubbi": None,
    }
    es = {}
    try:
        es = json.load(open(out + "_interno/esiti.json", encoding="utf-8")).get(idd, {})
    except Exception as ex:
        r["errore"] = "esiti assenti: %s" % type(ex).__name__
    if not es and not r["errore"]:
        r["errore"] = "atto assente dagli esiti di costruisci"
    if es.get("errore"):
        r["errore"] = es["errore"][:400]
        r["traccia"] = [x.strip() for x in (es.get("traccia") or "").split("\n") if x.strip().startswith("File ")][-3:]
    if es.get("fermo_dichiarato") and not r["errore"]:
        r["errore"] = ("rosso dichiarato: %s" % es["fermo_dichiarato"][0])[:400]
        r["rossi_dichiarati"] = len(es["fermo_dichiarato"])
    r["schema"] = len(es.get("schema") or [])
    r["schema_esempi"] = (es.get("schema") or [])[:3]
    r["bloccato"] = es.get("bloccato")
    r["dubbi"] = es.get("dubbi")
    for c in es.get("controlli", []):
        if c.get("nome") == "completezza contro la fonte grezza":
            r["persi"] = c["dettagli"].get("persi")
            m = re.search(r"in (\d+) tratti", c["dettagli"].get("riassunto", "") or "")
            r["tratti"] = int(m.group(1)) if m else None
            r["perdite"] = [p[:260] for p in (c.get("problemi") or [])[:8]]
        elif c.get("ok") is False:
            r["rossi_non_bloccanti"].append(c.get("nome"))
    try:
        righe = [x.split("\t") for x in open(out + "_interno/gate.tsv", encoding="utf-8").read().split("\n") if x]
        r["violazioni"] = len(righe)
        r["classi_viol"] = dict(collections.Counter(x[2] for x in righe if len(x) > 2))
        r["viol_esempi"] = [x[3][:120] for x in righe[:3] if len(x) > 3]
    except OSError:
        pass
    for d, _, fs in os.walk(out):
        r["bytes_uscita"] += sum(os.path.getsize(os.path.join(d, x)) for x in fs)
    r["verde"] = rc == 0 and not r["errore"]
    return r


def cmd_atto_d1(a):
    from parser import vigenza as V
    from parser.lettori import atto_da_registro
    from parser.lettori.akn import LettoreAKN
    from parser.normattiva import Fonte
    from ricerca_normattiva import repeal_dates as D

    L = a.lavoro
    ver = json.load(open(L + "/versioni.json"))
    fonte = Fonte(rete=False)
    atto = atto_da_registro(a.id)
    t0 = time.time()
    idx = [D.compatta(LettoreAKN(atto, fonte, vigenza=v["R"], grezzo=True).leggi()) for v in ver]
    os.makedirs(L + "/d1", exist_ok=True)
    for j, v in enumerate(ver):
        r = D.risali_versione(j, ver, lambda i: idx[i], V.abrogato_da)
        r["atto"] = a.id
        json.dump(r, open("%s/d1/%d_d1.json" % (L, j), "w"), ensure_ascii=False)
    print(json.dumps({"secondi_d1": round(time.time() - t0, 2)}))


CAMPI_RIGA = ("codice", "tipo", "anno", "strato", "peso", "denominazione", "numero", "cartella", "zip")


def _cfg_versione(ctx, cartella, path):
    c = re.sub(r"(?m)^(\s*akn_cache:\s*)\S+", lambda m: m.group(1) + cartella, ctx["cfg_base"], count=1)
    c = re.sub(r"(?m)^(\s*registro_aggiunti:\s*)\S+", lambda m: m.group(1) + ctx["L"] + "/registro.yaml", c, count=1)
    open(path, "w", encoding="utf-8").write(c)
    return path


def _indice_atto(ctx, R):
    return {
        ctx["id"]: {
            "codice": ctx["codice"],
            "data_gu": ctx["gu"],
            "denominazione": ctx["denominazione"],
            "corrente": R,
            "versioni_precedenti": [],
            "articoli_segnaposto": 0,
            "segnaposto_senza_data": [],
        }
    }


def _env0():
    env0 = dict(os.environ)
    env0.pop("KG_PARSER_CONFIG", None)
    return env0


def prepara_atto(r, D, limite=LIMITE_ATTO_S):
    t_atto = time.time()
    cod = r["codice"]
    L = "%s/lavoro/%s" % (D, chiave_atto(r))
    shutil.rmtree(L, ignore_errors=True)
    os.makedirs(L + "/akn")
    res = {k: r[k] for k in CAMPI_RIGA}
    res.update(
        n_versioni_catalogo=int(r["n_versioni"]),
        bytes_xml_zip=int(r["bytes_xml"]),
        versioni=[],
        note=[],
        verde=False,
        verde_ultima=False,
    )
    cfg_base = open(D + "/base/parser_base.yaml", encoding="utf-8").read()
    riservati = set(json.load(open(D + "/base/ids_registro.json")))
    with zipfile.ZipFile(r["zip"]) as zf:
        nomi = [n for n in zf.namelist() if n.startswith(r["cartella"] + "/") and "_%s_" % cod in n]
        ver, scartate = versioni_dai_nomi(nomi, r["gu"])
        if scartate:
            res["note"].append("%d versioni con la stessa data scartate" % len(scartate))
        byt = 0
        testo = b""
        for v in ver:
            x = decodifica(zf.read(v["nome"]))
            byt += len(x)
            testo = x
            with open("%s/akn/%s_%s.xml" % (L, cod, v["R"]), "wb") as f:
                f.write(x)
    res["bytes_xml"] = byt
    res["n_versioni"] = len(ver)
    if not ver:
        res["causa_lavoro"] = "nessuna versione riconosciuta nello zip"
        return res, None
    json.dump(ver, open(L + "/versioni.json", "w"))
    tu = testo.decode("utf-8", "replace")
    res["ref_ultima"] = tu.count("<ref ") + tu.count("<ref>")
    res["mod_ultima"] = tu.count("<textualMod") + tu.count("<passiveModifications")
    profilo = bool(RX_NOME_ART.search(tu))
    res["profilo"] = "attachment_articolo" if profilo else ""
    m = re.search(r"<docTitle[^>]*>(.*?)</docTitle>", tu, re.S)
    titolo = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(1))).strip() if m else r["cartella"]
    den = r["denominazione"]
    if den not in TIPI:
        res["causa_lavoro"] = "denominazione senza tipo: %s" % den
        shutil.rmtree(L, ignore_errors=True)
        return res, None
    tipo = TIPI[den][0]
    data = r["data_atto"] if re.fullmatch(r"\d{8}", r["data_atto"] or "") else (r["gu"] or "19000101").replace("-", "")
    idd = id_atto(tipo, str(r["anno"]), r["numero"], data, riservati)
    res["id"] = idd
    voce = {
        "id": idd,
        "estremi": {
            "tipo": tipo,
            "numero": r["numero"],
            "anno": int(r["anno"]) if int(r["anno"]) > 0 else int(data[:4]),
            "data": "%s-%s-%s" % (data[:4], data[4:6], data[6:8]),
            "titolo": titolo or r["cartella"],
        },
        "sorgente": "akn",
        "denominazione_normattiva": den,
    }
    if profilo:
        voce["profilo_ricerca"] = "attachment_articolo"
    json.dump({"atti": [voce]}, open(L + "/registro.yaml", "w"), ensure_ascii=False)
    ctx = {
        "L": L,
        "D": D,
        "codice": cod,
        "id": idd,
        "gu": r["gu"],
        "denominazione": den,
        "ver": ver,
        "cfg_base": cfg_base,
        "t_atto": t_atto,
    }
    json.dump(_indice_atto(ctx, ver[-1]["R"]), open(L + "/akn/indice.json", "w"))
    t0 = time.time()
    try:
        p = subprocess.run(
            [sys.executable, "-m", "ricerca_normattiva.reading", "atto_d1", "--lavoro", L, "--id", idd],
            env=dict(_env0(), KG_PARSER_CONFIG=_cfg_versione(ctx, L + "/akn", L + "/cfg_d1.yaml")),
            capture_output=True,
            text=True,
            cwd=L,
            timeout=limite,
        )
        rc_d1, err_d1 = p.returncode, p.stderr[-1500:]
    except subprocess.TimeoutExpired:
        rc_d1, err_d1 = -9, "tempo limite"
    res["secondi_d1"] = round(time.time() - t0, 2)
    res["rc_d1"] = rc_d1
    if rc_d1:
        res["errore_d1"] = err_d1
    ctx["rc_d1"] = rc_d1
    return res, ctx


def costruisci_versione(ctx, j, timeout, tieni=None, dopo=None):
    L, cod, idd, v = ctx["L"], ctx["codice"], ctx["id"], ctx["ver"][j]
    cd = "%s/c%d" % (L, j)
    shutil.rmtree(cd, ignore_errors=True)
    os.makedirs(cd)
    for u in ctx["ver"][: j + 1]:
        os.symlink("%s/akn/%s_%s.xml" % (L, cod, u["R"]), "%s/%s_%s.xml" % (cd, cod, u["R"]))
    json.dump(_indice_atto(ctx, v["R"]), open(cd + "/indice.json", "w"))
    if os.path.exists("%s/d1/%d_d1.json" % (L, j)):
        shutil.copy("%s/d1/%d_d1.json" % (L, j), "%s/%s_d1.json" % (cd, cod))
    out = "%s/o%d" % (L, j)
    shutil.rmtree(out, ignore_errors=True)
    shutil.rmtree(out + "_interno", ignore_errors=True)
    t0 = time.time()
    try:
        p = subprocess.run(
            [sys.executable, "-m", "parser.costruisci", "--out", out, "--atto", idd],
            env=dict(_env0(), KG_PARSER_CONFIG=_cfg_versione(ctx, cd, cd + ".yaml")),
            capture_output=True,
            text=True,
            cwd=L,
            timeout=timeout,
        )
        rc = p.returncode
        coda = p.stderr[-600:]
    except subprocess.TimeoutExpired:
        rc, coda = -9, "tempo limite"
    e = esito_versione(out, idd, rc, round(time.time() - t0, 2))
    e["V"] = v["V"]
    e["R"] = v["R"]
    if rc != 0 and not e["errore"] and not e["bloccato"] and not e["violazioni"] and not e["schema"]:
        e["errore"] = coda or "rc %s senza dettagli" % rc
    try:
        imp = nodi_del_doc(json.load(open("%s_interno/%s.json" % (out, idd), encoding="utf-8")))
    except Exception:
        imp = None
    if tieni:
        for s in ("", "_interno"):
            if os.path.isdir(out + s):
                shutil.copytree(out + s, "%s/V%d%s" % (tieni, v["V"], s), dirs_exist_ok=False)
    if dopo is not None:
        dopo(j, out)
    shutil.rmtree(cd, ignore_errors=True)
    shutil.rmtree(out, ignore_errors=True)
    shutil.rmtree(out + "_interno", ignore_errors=True)
    return e, imp


def riunisci_atto(res, ctx, esiti):
    per_grafo = []
    for j, x in enumerate(esiti):
        if x is None:
            v = ctx["ver"][j]
            res["versioni"].append(
                {
                    "V": v["V"],
                    "R": v["R"],
                    "rc": None,
                    "secondi": 0,
                    "verde": False,
                    "errore": "versione mancante nella riunione",
                }
            )
            continue
        e, imp = x
        if imp is not None:
            per_grafo.append(imp)
        res["versioni"].append(e)
    res["grafo"] = conta_grafo(per_grafo)
    res["grafo_versioni_lette"] = len(per_grafo)
    res["verde"] = (
        len(res["versioni"]) == len(ctx["ver"]) and all(x.get("verde") for x in res["versioni"]) and ctx["rc_d1"] == 0
    )
    res["verde_ultima"] = bool(res["versioni"] and res["versioni"][-1].get("verde")) and ctx["rc_d1"] == 0
    res["secondi_atto"] = round(time.time() - ctx["t_atto"], 2)
    res["secondi_costruzione"] = round(sum(x.get("secondi", 0) for x in res["versioni"]), 2)
    res["bytes_uscita"] = sum(x.get("bytes_uscita", 0) for x in res["versioni"])
    return res


def lavora_atto(r, D, limite=LIMITE_ATTO_S, tieni=None, dopo_versione=None, dopo_atto=None):
    res, ctx = prepara_atto(r, D, limite)
    if ctx is None:
        return res
    t_atto = ctx["t_atto"]
    esiti = []
    for j, v in enumerate(ctx["ver"]):
        if time.time() - t_atto > limite:
            esiti.append(
                (
                    {
                        "V": v["V"],
                        "rc": -9,
                        "secondi": 0,
                        "verde": False,
                        "errore": "tempo limite dell'atto, versione non fatta",
                    },
                    None,
                )
            )
            continue
        dopo = (lambda jj, out: dopo_versione(ctx, jj, out)) if dopo_versione else None
        esiti.append(costruisci_versione(ctx, j, max(60, limite - (time.time() - t_atto)), tieni, dopo))
    res = riunisci_atto(res, ctx, esiti)
    if dopo_atto is not None:
        dopo_atto(res, ctx)
    if tieni and os.path.isdir(ctx["L"] + "/d1"):
        shutil.copytree(ctx["L"] + "/d1", tieni + "/d1")
    shutil.rmtree(ctx["L"], ignore_errors=True)
    return res


def _riga(a):
    c = [
        r
        for r in leggi_campione(a.campione)
        if r["codice"] == a.codice and (not a.chiave or chiave_atto(r) == a.chiave)
    ]
    if len(c) != 1:
        raise SystemExit("codice %s: %d righe nel campione (serve --chiave)" % (a.codice, len(c)))
    return c[0]


def cmd_grande_prepara(a):
    r = _riga(a)
    res, ctx = prepara_atto(r, a.dir, a.limite)
    K = "%s/grandi/%s" % (a.dir, chiave_atto(r))
    shutil.rmtree(K, ignore_errors=True)
    os.makedirs(K + "/esiti")
    json.dump(res, open(K + "/res0.json", "w"), ensure_ascii=False)
    if ctx is not None:
        json.dump(ctx, open(K + "/contesto.json", "w"), ensure_ascii=False)
    print(
        chiave_atto(r),
        "versioni",
        res.get("n_versioni"),
        "rc_d1",
        res.get("rc_d1"),
        "secondi_d1",
        res.get("secondi_d1"),
        flush=True,
    )


def cmd_grande_versioni(a):
    r = _riga(a)
    K = "%s/grandi/%s" % (a.dir, chiave_atto(r))
    ctx = json.load(open(K + "/contesto.json"))
    t0 = time.time()
    for j in range(len(ctx["ver"])):
        if j % a.n != a.task:
            continue
        p = "%s/esiti/V%d.json" % (K, j)
        if os.path.exists(p):
            continue
        if time.time() - t0 > a.limite:
            print("V%d non fatta: tempo limite del task" % j, flush=True)
            continue
        tieni = None
        if a.tieni:
            tieni = a.tieni
            os.makedirs(tieni, exist_ok=True)
        dopo = (lambda jj, out: _gancio_versione(ctx, jj, out)) if a.storico else None
        e, imp = costruisci_versione(ctx, j, max(60, a.limite - (time.time() - t0)), tieni, dopo)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"esito": e, "impronte": imp, "nodo": os.uname().nodename, "task": a.task}, f, ensure_ascii=False)
        os.replace(p + ".tmp", p)
        print("V%d %s %.0fs" % (j, "ok" if e.get("verde") else "failed", e.get("secondi", 0)), flush=True)


def cmd_grande_riunisci(a):
    r = _riga(a)
    K = "%s/grandi/%s" % (a.dir, chiave_atto(r))
    res = json.load(open(K + "/res0.json"))
    out = "%s/atti/%s.json" % (a.dir, chiave_atto(r))
    os.makedirs(a.dir + "/atti", exist_ok=True)
    if not os.path.exists(K + "/contesto.json"):
        json.dump(res, open(out, "w"), ensure_ascii=False)
        return
    ctx = json.load(open(K + "/contesto.json"))
    esiti = []
    for j in range(len(ctx["ver"])):
        p = "%s/esiti/V%d.json" % (K, j)
        if os.path.exists(p):
            x = json.load(open(p))
            esiti.append((x["esito"], x["impronte"]))
        else:
            esiti.append(None)
    res = riunisci_atto(res, ctx, esiti)
    res["spezzato"] = {"versioni": len(ctx["ver"]), "mancanti": sum(1 for x in esiti if x is None)}
    if a.storico:
        ctx["D"] = a.dir
        _gancio_atto(res, ctx)
    with open(out + ".tmp", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    os.replace(out + ".tmp", out)
    print(
        chiave_atto(r),
        "ok" if res["verde"] else "failed",
        "versioni",
        len(esiti),
        "mancanti",
        res["spezzato"]["mancanti"],
        flush=True,
    )


def cmd_intero(a):
    r = _riga(a)
    os.makedirs(a.dir + "/atti", exist_ok=True)
    if a.tieni:
        os.makedirs(a.tieni, exist_ok=True)
    res = lavora_atto(r, a.dir, a.limite, tieni=a.tieni or None)
    json.dump(res, open("%s/atti/%s.json" % (a.dir, chiave_atto(r)), "w"), ensure_ascii=False)
    print(chiave_atto(r), "ok" if res["verde"] else "failed", res.get("secondi_atto"), flush=True)


def _gancio_versione(ctx, j, out):
    from ricerca_normattiva import storicizza as S

    try:
        S.raccogli_versione(ctx, j, out)
    except Exception as ex:
        ctx.setdefault("errori_storico", []).append("V%d: %s: %s" % (j, type(ex).__name__, str(ex)[:200]))


def _gancio_atto(res, ctx):
    from ricerca_normattiva import storicizza as S

    try:
        S.storicizza_atto(res, ctx)
        if ctx.get("errori_storico"):
            res["storico"]["verde"] = False
            res["storico"]["errori"] = ctx["errori_storico"][:5]
    except Exception as ex:
        res["storico"] = {
            "verde": False,
            "errore": "%s: %s" % (type(ex).__name__, str(ex)[:300]),
            "errori": ctx.get("errori_storico", [])[:5],
        }


def cmd_task(a):
    c = sorted(leggi_campione(a.campione), key=lambda r: (-int(r["bytes_xml"]), r["codice"]))
    if a.codici:
        vog = set(a.codici.split(","))
        c = [r for r in c if r["codice"] in vog]
    os.makedirs(a.dir + "/atti", exist_ok=True)
    for i, r in enumerate(c):
        if i % a.n != a.task:
            continue
        p = "%s/atti/%s.json" % (a.dir, chiave_atto(r))
        if os.path.exists(p):
            continue
        t0 = time.time()
        try:
            if getattr(a, "storico", False):
                res = lavora_atto(r, a.dir, a.limite, dopo_versione=_gancio_versione, dopo_atto=_gancio_atto)
            else:
                res = lavora_atto(r, a.dir, a.limite)
        except Exception as ex:
            res = {
                k: r[k]
                for k in ("codice", "tipo", "anno", "strato", "peso", "denominazione", "numero", "cartella", "zip")
            }
            res.update(
                versioni=[],
                verde=False,
                verde_ultima=False,
                causa_lavoro="%s: %s" % (type(ex).__name__, ex),
                secondi_atto=round(time.time() - t0, 2),
            )
            shutil.rmtree("%s/lavoro/%s" % (a.dir, chiave_atto(r)), ignore_errors=True)
        res["task"] = a.task
        res["nodo"] = os.uname().nodename
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False)
        os.replace(p + ".tmp", p)
        print(
            r["codice"],
            r["strato"],
            "ok" if res.get("verde") else "failed",
            res.get("n_versioni"),
            res.get("secondi_atto"),
            flush=True,
        )


def alias_riservati(t, frame):
    import yaml

    y = yaml.safe_load(t)
    riservati = {x["id"] for x in y["atti"]}
    cand = {}
    for r in csv.DictReader(open(frame, encoding="utf-8"), delimiter="\t"):
        tp = TIPI.get(r["denominazione"])
        if not tp or not re.fullmatch(r"[1-9]\d*", r["numero"] or ""):
            continue
        c = "%s-%s-%s" % (tp[0], r["anno"], r["numero"])
        if c in riservati:
            data = (
                r["data_atto"]
                if re.fullmatch(r"\d{8}", r["data_atto"] or "")
                else (r["gu"] or "19000101").replace("-", "")
            )
            al = id_atto(tp[0], r["anno"], r["numero"], data, riservati)
            cand.setdefault(al, set()).add(c)
    ambigui = {al: sorted(cs) for al, cs in cand.items() if len(cs) > 1}
    alias = {al: next(iter(cs)) for al, cs in cand.items() if len(cs) == 1}
    if "alias_atti" not in y or y["alias_atti"] != {}:
        raise ValueError("configurazione senza «alias_atti: {}» da riempire")
    t2, k = re.subn(
        r"(?m)^alias_atti:\s*\{\}\s*$", lambda m: "alias_atti: " + json.dumps(dict(sorted(alias.items()))), t
    )
    if k != 1 or yaml.safe_load(t2)["alias_atti"] != alias:
        raise ValueError("alias_atti non scritto")
    print(
        "alias degli id riservati (alias_atti):", dict(sorted(alias.items())), "senza alias perche' ambigui:", ambigui
    )
    return t2


def cmd_base(a):
    import yaml

    D, wt = a.dir, a.wt
    B = D + "/base"
    for s in (
        "fase0_akn",
        "estrai_cache",
        "fonti_aggiunte",
        "lavoro_aggiunti",
        "allegati_grafici",
        "pagine",
        "akn_vuota",
    ):
        os.makedirs("%s/%s" % (B, s), exist_ok=True)
    sub = {
        "akn_scaricati": B + "/fase0_akn",
        "akn_cache": B + "/akn_vuota",
        "estrai_cache": B + "/estrai_cache",
        "registro_aggiunti": B + "/registro_vuoto.yaml",
        "fonti_aggiunte": B + "/fonti_aggiunte",
        "lavoro_aggiunti": B + "/lavoro_aggiunti",
        "cartella_lavoro": B + "/allegati_grafici",
        "pagine_rasterizzate": B + "/pagine",
    }
    open(B + "/registro_vuoto.yaml", "w").write("atti: []\n")
    visti = {k: 0 for k in sub}
    righe = []
    for x in open(wt + "/configs/parser.yaml", encoding="utf-8").read().split("\n"):
        m = re.match(r"^(\s*)([a-z_]+):(\s*)(\S+)(.*)$", x)
        if m and m.group(2) in sub:
            visti[m.group(2)] += 1
            x = "%s%s:%s%s%s" % (m.group(1), m.group(2), m.group(3), sub[m.group(2)], m.group(5))
        righe.append(x)
    if not all(v == 1 for v in visti.values()):
        raise ValueError(visti)
    t = "\n".join(righe)
    gia = yaml.safe_load(t)
    nuove = "".join(
        '    %s: "%s"\n' % s for s in sorted({v for v in TIPI.values()}) if s[0] not in gia["rendi"]["sigle"]
    )
    t, k = re.subn(r"(?m)^(  sigle:\n)(    dlgs:)", lambda m: m.group(1) + nuove + m.group(2), t, count=1)
    if k != 1:
        raise ValueError("sigle non trovate")
    t, k = re.subn(r"(?m)^(\s*perdite_nel_rapporto:\s*)\d+", lambda m: m.group(1) + "8", t, count=1)
    if getattr(a, "frame", ""):
        t = alias_riservati(t, a.frame)
    open(B + "/parser_base.yaml", "w", encoding="utf-8").write(t)
    json.dump(sorted(x["id"] for x in yaml.safe_load(t)["atti"]), open(B + "/ids_registro.json", "w"))
    print("base scritta", B, "sigle aggiunte:", nuove.count("\n"))


def main():
    ap = argparse.ArgumentParser()
    s = ap.add_subparsers(dest="cmd", required=True)
    p = s.add_parser("campione")
    p.add_argument("--frame", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--n", type=int, default=N_CAMPIONE)
    p.add_argument("--seme", type=int, default=SEME)
    p = s.add_parser("base")
    p.add_argument("--wt", required=True)
    p.add_argument("--dir", required=True)
    p.add_argument(
        "--frame",
        default="",
        help="fase 2: correzioni degli id riservati ripetute con l'id con la data (alias_riservati)",
    )
    p = s.add_parser("task")
    p.add_argument("--campione", required=True)
    p.add_argument("--dir", required=True)
    p.add_argument("--task", type=int, required=True)
    p.add_argument("--n", type=int, required=True)
    p.add_argument("--limite", type=int, default=LIMITE_ATTO_S)
    p.add_argument("--codici", default="")
    p.add_argument("--storico", action="store_true", help="4c: storicizzazione per partizione di ogni atto (D/storico)")
    p = s.add_parser("atto_d1")
    p.add_argument("--lavoro", required=True)
    p.add_argument("--id", required=True)
    for nome in ("grande_prepara", "grande_versioni", "grande_riunisci", "intero"):
        p = s.add_parser(nome)
        p.add_argument("--campione", required=True)
        p.add_argument("--dir", required=True)
        p.add_argument("--codice", required=True)
        p.add_argument("--chiave", default="")
        p.add_argument("--limite", type=int, default=LIMITE_ATTO_S)
        p.add_argument(
            "--tieni", default="", help="cartella dove copiare l'uscita di ogni versione (prova intero contro spezzato)"
        )
        p.add_argument("--storico", action="store_true", help="4c: storicizzazione (grande_versioni e grande_riunisci)")
        if nome == "grande_versioni":
            p.add_argument("--task", type=int, required=True)
            p.add_argument("--n", type=int, required=True)
    a = ap.parse_args()
    {
        "campione": cmd_campione,
        "base": cmd_base,
        "task": cmd_task,
        "atto_d1": cmd_atto_d1,
        "grande_prepara": cmd_grande_prepara,
        "grande_versioni": cmd_grande_versioni,
        "grande_riunisci": cmd_grande_riunisci,
        "intero": cmd_intero,
    }[a.cmd](a)


if __name__ == "__main__":
    main()
