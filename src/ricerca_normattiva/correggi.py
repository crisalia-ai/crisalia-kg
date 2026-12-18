"""Applies the declared correction rules to the CSV files, marking every derived value."""

import argparse
import collections
import csv
import datetime
import hashlib
import html
import json
import os
import re
import shutil
import sys

import yaml

from ricerca_normattiva import time_config as TW

csv.field_size_limit(1 << 30)
SEP = "\x1f"
REGOLE = ("r1", "r2", "r3", "r4", "r5", "r6")
REGOLE_V32 = ("r0", "r1b", "r3b", "r8")
DIPENDE = {"r1b": "r1", "r3b": "r3"}


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def leggi_regole(config, ambiente=None):
    ambiente = os.environ if ambiente is None else ambiente
    with open(config, encoding="utf-8") as f:
        c = yaml.safe_load(f)
    sez = c.get("regole")
    if not isinstance(sez, dict):
        raise SystemExit("configurazione senza sezione regole: %s" % config)
    if "r7" in sez:
        raise SystemExit(
            "regole.r7 in %s: R7 e' una regola di lettura, non di correggi (chiave che nessuno legge)" % config
        )
    out = {}
    for r in REGOLE + REGOLE_V32:
        if r not in sez and r in REGOLE:
            raise SystemExit("regole.%s mancante in %s" % (r, config))
        if r not in sez and "CFG_REGOLE_" + r.upper() not in ambiente:
            continue
        v = str(ambiente.get("CFG_REGOLE_" + r.upper(), sez.get(r)))
        if v not in ("0", "1"):
            raise SystemExit("regole.%s deve essere 0 o 1, trovato %r" % (r, v))
        out[r] = v == "1"
    for r, base in DIPENDE.items():
        if out.get(r) and not out[base]:
            raise SystemExit("regole.%s richiede regole.%s" % (r, base))
    return out, str(sez.get("espressioni") or "")


def carica_espressioni(percorso, codice):
    if not percorso:
        return None, ""
    p = percorso if os.path.isabs(percorso) else os.path.join(codice or ".", percorso)
    if not os.path.exists(p):
        raise SystemExit("file delle espressioni non trovato: %s" % p)
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f), sha256_file(p)


def nome_col(c):
    return c if c.startswith(":") else c.split(":")[0]


class Lettore:
    def __init__(self, path):
        self.f = open(path, encoding="utf-8", newline="")
        self.r = csv.reader(self.f)
        self.header = next(self.r)
        self.ix = {nome_col(c): i for i, c in enumerate(self.header)}

    def __iter__(self):
        return self.r

    def chiudi(self):
        self.f.close()


class Scrittore:
    def __init__(self, path, header):
        self.f = open(path, "w", encoding="utf-8", newline="")
        self.w = csv.writer(self.f)
        self.w.writerow(header)

    def riga(self, r):
        self.w.writerow(r)

    def chiudi(self):
        self.f.close()


def flags(s):
    return [x for x in s.split(SEP) if x]


def aggiungi(lista_s, *nuovi):
    v = flags(lista_s)
    for n in nuovi:
        if n and n not in v:
            v.append(n)
    return SEP.join(v)


def _fl(s):
    f = 0
    for c in s or "":
        f |= {"i": re.I, "s": re.S, "m": re.M}[c]
    return f


def _rx(e, chiave):
    if not isinstance(e, dict) or "regex" not in e:
        raise SystemExit("espressione mancante: %s" % chiave)
    return re.compile(e["regex"].strip("\n"), _fl(e.get("flags")))


class Espressioni:
    def __init__(self, c, regole):
        self.c = c
        if regole["r1"]:
            self.r1 = _rx(c["r1"]["segnaposto"], "r1.segnaposto")
            self.r1_stato, self.r1_flag, self.r1_regola = c["r1"]["stato"], c["r1"]["flag"], c["r1"]["regola_atto"]
            self.r1_pre = c["r1"]["prefisso_preambolo"]
        if regole["r2"] or regole["r3"]:
            r3 = c["r3"]
            self.r3_nota = _rx(r3["nota_redazionale"], "r3.nota_redazionale")
            self.r3_parola = _rx(r3["parola"], "r3.parola")
            self.r3_regole = [
                (
                    x["classe"],
                    _rx(x, "r3.regole"),
                    x["su"],
                    _rx(x["togli"], "r3.togli") if x.get("togli") else None,
                    x.get("maiuscolo", False),
                )
                for x in r3["regole"]
            ]
            self.r3_nota_default, self.r3_senza_parole, self.r3_testo = (
                r3["classe_nota_altro"],
                r3["classe_senza_parole"],
                r3["classe_testo"],
            )
        if regole["r3b"]:
            b = c["r3b"]
            k = [x for x in self.r3_regole if x[0] == b["classe"]]
            if len(k) != 1:
                raise SystemExit("r3b.classe deve essere una sola classe di r3.regole: %r" % b["classe"])
            self.r3b_classe, self.r3b_togli, self.r3b_regola = b["classe"], k[0][3], b["regola"]
            self.r3b_titolo, self.r3b_parola = (
                _rx(b["titolo"], "r3b.titolo"),
                _rx(b["parola_maiuscola"], "r3b.parola_maiuscola"),
            )
            self.r3b_end = tuple(b["prefissi_end"])
        if regole["r1b"]:
            self.r1b_comma, self.r1b_regola = c["r1b"]["prefisso_comma"], c["r1b"]["regola"]
        if regole["r0"]:
            r0 = c["r0"]
            self.r0_flag_sostituito, self.r0_stato_sostituito, self.r0_stato, self.r0_flag, self.r0_regola = (
                r0[k]
                for k in ("flag_sostituito_stesso_giorno", "stato_sostituito_stesso_giorno", "stato", "flag", "regola")
            )
        if regole["r8"]:
            self.r8_regola = c["r8"]["regola"]
        if regole["r2"]:
            self.r2_da_r3 = c["r2"]["da_classe_r3"]
            self.r2_flag = c["r2"]["flag"]
        self.r4_flag_novella = c["r4"]["flag_novella"]
        if regole["r5"]:
            r5 = c["r5"]
            self.r5_rx = _rx(r5, "r5")
            self.r5_mesi = {m.upper(): i + 1 for i, m in enumerate(r5["mesi"])}
            self.r5_giorni = int(r5["finestra_giorni"])
            self.r5_metodo = r5["metodo_atti"]
        if regole["r6"]:
            r6 = c["r6"]
            self.r6_origini = set(r6["origini"])
            self.r6_prefisso_ripiego = r6["prefisso_ripiego"]
            self.r6_stato, self.r6_causa = r6["stato"], r6["causa"]
            self.cc_nuovo, self.cc_vecchio, self.cc_regola = (
                r6["codice_civile"]["atto_nuovo"],
                r6["codice_civile"]["atto_vecchio"],
                r6["codice_civile"]["regola"],
            )
            self.cc_livello = r6["codice_civile"]["livello"]
            self.r6_regola = r6["regola"]


def norm(t):
    return re.sub(r"\s+", " ", html.unescape(t or ""))


def classe_r3(t, E):
    t = norm(t)
    nota = bool(E.r3_nota.match(t))
    u = t.upper()
    for classe, rx, su, togli, mai in E.r3_regole:
        if su == "nota" and not nota:
            continue
        x = u if mai else t
        if togli is not None:
            x = togli.sub(" ", x)
        if rx.search(x):
            return classe
    if nota:
        return E.r3_nota_default
    return E.r3_testo if E.r3_parola.search(t) else E.r3_senza_parole


def giorno_dopo(d):
    return (datetime.date.fromisoformat(d) + datetime.timedelta(days=1)).isoformat()


def contigui(a, b, i_al, i_dal):
    return bool(a[i_al]) and giorno_dopo(a[i_al]) == b[i_dal]


def giorni_fra(a, b):
    return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days


class Contesto:
    def __init__(self, csv_in, out, regole, E, catalogo):
        self.i, self.o, self.R, self.E, self.catalogo = csv_in, out, regole, E, catalogo
        self.n = collections.Counter()
        self.esempi = collections.defaultdict(list)
        self.A = {}
        self.act_first = {}
        self.ends_visti = set()
        self.target = {}
        self.scritti = {}
        self.per_anno_num = collections.defaultdict(set)
        self.data_atto = {}
        self.id_atti = set()
        self.d30 = collections.Counter()
        self.nuovi30 = collections.Counter()
        self.stato_delta = collections.Counter()
        self.audit = {}

    def ex(self, k, v):
        if len(self.esempi[k]) < 20:
            self.esempi[k].append(v)


def pre_atti(cx):
    L = Lettore(os.path.join(cx.i, "nodi_atto.csv"))
    ix = L.ix
    dc = {}
    if cx.R["r6"]:
        if not cx.catalogo or not os.path.exists(cx.catalogo):
            raise SystemExit("R6 accesa: serve il catalogo (--catalogo)")
        with open(cx.catalogo, encoding="utf-8") as f:
            for l in f:
                if l.startswith("#") or l.startswith("codice\t"):
                    continue
                p = l.rstrip("\n").split("\t")
                if len(p) > 9 and re.match(r"^\d{8}$", p[9]):
                    dc[p[0]] = "%s-%s-%s" % (p[9][:4], p[9][4:6], p[9][6:8])
    rid = re.compile(r"^([a-z]+)-(\d{4})-(\d+)$")
    for row in L:
        i = row[ix["id"]]
        cx.id_atti.add(i)
        m = rid.match(row[ix["id_canonico"]] or i)
        if m:
            cx.per_anno_num[(m.group(2), str(int(m.group(3))))].add(i)
        if cx.R["r6"]:
            d = dc.get(row[ix["codice"]])
            m0 = re.match(r"^[a-z]+-(\d{4})-", row[ix["id_canonico"]] or i)
            if d and m0 and d[:4] != m0.group(1):
                cx.n["V31_R6_atti_data_catalogo_anno_diverso"] += 1
                d = None
            if d:
                cx.data_atto[i] = (d, "catalogo")
            else:
                m = re.match(r"^[a-z]+-(\d{4})-", i)
                if m:
                    cx.data_atto[i] = (m.group(1), "anno_id")
    L.chiudi()


def chiavi_novelle(cx):
    L = Lettore(os.path.join(cx.i, "archi_novella.csv"))
    ix = L.ix
    for row in L:
        cx.target.setdefault((row[ix[":END_ID"]], row[ix["dal"]]), [0, 0, 0])
    L.chiudi()


def passata_intervalli(cx):
    R, E, n = cx.R, cx.E, cx.n
    scrivi = R["r0"] or R["r1"] or R["r4"]
    per_atto = R["r0"] or R["r1b"]
    L = Lettore(os.path.join(cx.i, "nodi_intervallo.csv"))
    ix = L.ix
    I_ID, I_P, I_DAL, I_AL, I_ST, I_FL, I_RUB, I_TX, I_IMP = (
        ix[k] for k in ("id", "partizione", "dal", "al", "stato", "flag", "rubrica", "testo", "impronta")
    )
    I_MF, I_RIC = ix["motivo_fine"], ix["ricavato"]
    NH = len(L.header)
    extra = ["stato_fonte", "dal_fonti:string[]", "regole_v31:string[]"] + (
        ["gemello", "n_gemelli:long"] if R["r0"] else []
    )
    if scrivi:
        W = Scrittore(os.path.join(cx.o, "nodi_intervallo.csv"), L.header + extra)
    if R["r4"]:
        WH = Scrittore(os.path.join(cx.o, "archi_ha_intervallo.csv"), [":START_ID", ":END_ID", ":TYPE"])
        WS = Scrittore(os.path.join(cx.o, "archi_segue.csv"), [":START_ID", ":END_ID", ":TYPE"])
    visti = set()
    atti_visti = set()
    end_n = {e for (e, _d) in cx.target}
    nrighe = 0
    nuovi = 0

    def marca_r1(pid, rows):
        for i, row in enumerate(rows):
            if int(row[I_ID].rsplit("#", 1)[1]) != i:
                raise SystemExit("ordine degli intervalli non per k in %s" % pid)
        atto = pid.split("/", 1)[0]
        for row in rows:
            if row[I_DAL] and row[I_DAL] < cx.act_first.get(atto, "9999"):
                cx.act_first[atto] = row[I_DAL]
        if pid in end_n:
            cx.ends_visti.add(pid)
        nuovi_r = [row + [""] * len(extra) for row in rows]
        if R["r1"]:
            for row in nuovi_r:
                if E.r1.match(row[I_TX]):
                    row[NH] = row[I_ST]
                    row[I_ST] = E.r1_stato
                    row[I_FL] = aggiungi(row[I_FL], E.r1_flag)
                    row[I_RIC] = "true"
                    row[NH + 2] = "R1"
                    n["V31_R1_intervalli"] += 1
                    n["V31_R1_intervalli_stato_fonte=" + row[NH]] += 1
                    a = cx.A.setdefault(atto, [0, 0, 0, "", 0])
                    a[2] += 1
                    if row[I_DAL] > a[3]:
                        a[3] = row[I_DAL]
        return nuovi_r

    def decaduto_a(desc, s):
        for r in desc:
            if r[I_DAL] and r[I_DAL] <= s and (not r[I_AL] or r[I_AL] >= s) and r[I_TX].strip():
                return bool(E.r1.match(r[I_TX]))
        return False

    def r1b_atto(gruppi):
        for i, g in enumerate(gruppi):
            pid = g[0]
            if "/" not in pid or pid.rsplit("/", 1)[1].startswith(E.r1b_comma):
                continue
            desc = []
            j = i + 1
            while j < len(gruppi) and gruppi[j][0].startswith(pid + "/"):
                desc.extend(gruppi[j][2])
                j += 1
            if not any(E.r1.match(r[I_TX]) for r in desc):
                continue
            atto = pid.split("/", 1)[0]
            for m in g[2]:
                if m[I_TX].strip() or not m[I_DAL] or not decaduto_a(desc, m[I_DAL]):
                    continue
                m[NH] = m[I_ST]
                m[I_ST] = E.r1_stato
                m[I_FL] = aggiungi(m[I_FL], E.r1_flag)
                m[I_RIC] = "true"
                m[NH + 2] = aggiungi(m[NH + 2], E.r1b_regola)
                n["V32_R1b_intervalli"] += 1
                n["V32_R1b_intervalli_stato_fonte=" + m[NH]] += 1
                n["V32_R1b_intervalli|tipo=" + pid.rsplit("/", 1)[1].split("-")[0]] += 1
                cx.ex("R1b", [m[I_ID], m[I_DAL], m[I_AL]])
                a = cx.A.setdefault(atto, [0, 0, 0, "", 0])
                a[2] += 1
                if m[I_DAL] > a[3]:
                    a[3] = m[I_DAL]

    def chiudi(pid, rows, nuovi_r):
        atto = pid.split("/", 1)[0]
        parts = pid.split("/")
        if R["r1"]:
            ult = nuovi_r[-1]
            a = cx.A.setdefault(atto, [0, 0, 0, "", 0])
            if (
                not ult[I_AL]
                and (ult[I_TX].strip() or ult[I_RUB].strip())
                and not (len(parts) > 1 and parts[1].startswith(E.r1_pre))
            ):
                a[0] += 1
                per_r1b = R["r1b"] and ult[I_ST] == E.r1_stato and E.r1b_regola in flags(ult[NH + 2])
                a[1] += int(bool(E.r1.match(ult[I_TX])) or per_r1b)
                a[4] += int(per_r1b)
        via = [False] * len(rows)
        if R["r4"]:
            out_rows = []
            i = 0
            while i < len(nuovi_r):
                j = i
                while j + 1 < len(nuovi_r) and (nuovi_r[j + 1][I_IMP], nuovi_r[j + 1][I_RUB], nuovi_r[j + 1][I_ST]) == (
                    nuovi_r[i][I_IMP],
                    nuovi_r[i][I_RUB],
                    nuovi_r[i][I_ST],
                ):
                    if not contigui(nuovi_r[j], nuovi_r[j + 1], I_AL, I_DAL):
                        n["V31_R4_coppie_con_buco_non_fuse"] += 1
                        break
                    j += 1
                if j == i:
                    out_rows.append(nuovi_r[i])
                else:
                    m = list(nuovi_r[i])
                    ufl = set()
                    for q in range(i, j + 1):
                        ufl.update(flags(nuovi_r[q][I_FL]))
                        if q > i:
                            via[q] = True
                            n["V31_R4_coppie"] += 1
                    if "dopo_non_letto" in ufl and "dopo_non_letto" not in flags(m[I_FL]):
                        n["V31_R4_flag_dopo_non_letto_non_del_primo"] += 1
                    m[I_FL] = SEP.join(sorted(ufl))
                    m[I_AL] = nuovi_r[j][I_AL]
                    m[I_MF] = nuovi_r[j][I_MF]
                    m[I_RIC] = "true"
                    m[NH + 1] = SEP.join(nuovi_r[q][I_DAL] for q in range(i, j + 1))
                    m[NH + 2] = aggiungi(m[NH + 2], "R4")
                    n["V31_R4_corse"] += 1
                    out_rows.append(m)
                i = j + 1
            for k, m in enumerate(out_rows):
                m[I_ID] = m[I_ID].rsplit("#", 1)[0] + "#%d" % k
            prec = None
            for m in out_rows:
                WH.riga([pid, m[I_ID], "HA_INTERVALLO"])
                if prec:
                    WS.riga([prec, m[I_ID], "SEGUE"])
                    n["V31_SEGUE"] += 1
                prec = m[I_ID]
            nuovi_r = out_rows
        if R["r4"] or R["r8"]:
            for q, row in enumerate(rows):
                d = row[I_DAL]
                if not d:
                    continue
                for k in range(1, len(parts) + 1):
                    t = cx.target.get(("/".join(parts[:k]), d))
                    if t is not None:
                        t[0] += 1
                        if not via[q]:
                            t[1] += 1
                        elif k == len(parts):
                            t[2] += 1
        return nuovi_r

    def r0_atto(righe):
        gem = collections.defaultdict(list)
        for r in righe:
            if E.r0_flag_sostituito not in flags(r[I_FL]):
                gem[(r[I_IMP], r[I_DAL])].append(r[I_ID])
        for r in righe:
            if E.r0_flag_sostituito not in flags(r[I_FL]):
                continue
            n["V32_R0_z1"] += 1
            if not (r[I_TX].strip() or r[I_RUB].strip()):
                n["V32_R0_z1_vuoti_senza_gemello"] += 1
                continue
            g = gem.get((r[I_IMP], r[I_DAL]))
            if not g:
                n["V32_R0_senza_gemello"] += 1
                continue
            if r[I_ST] != E.r0_stato_sostituito:
                n["V32_R0_con_gemello_stato_diverso=" + r[I_ST]] += 1
                continue
            r[NH] = r[I_ST]
            r[I_ST] = E.r0_stato
            r[I_FL] = aggiungi(r[I_FL], E.r0_flag)
            r[I_RIC] = "true"
            r[NH + 2] = aggiungi(r[NH + 2], E.r0_regola)
            r[NH + 3] = min(g)
            r[NH + 4] = str(len(g))
            n["V32_R0_duplicati"] += 1
            n["V32_R0_gemelli=%d" % min(len(g), 3)] += 1
            cx.ex("R0", [r[I_ID], r[NH + 3], len(g)])

    def scrivi_righe(righe):
        nonlocal nuovi
        if scrivi:
            for row in righe:
                W.riga(row)
        nuovi += len(righe)

    buf = []

    def svuota():
        if not buf:
            return
        if R["r1b"]:
            r1b_atto(buf)
        finali = []
        for g in buf:
            finali.extend(chiudi(*g))
        if R["r0"]:
            r0_atto(finali)
        scrivi_righe(finali)
        buf.clear()

    def gruppo(pid, rows):
        nr = marca_r1(pid, rows)
        if not per_atto:
            scrivi_righe(chiudi(pid, rows, nr))
            return
        atto = pid.split("/", 1)[0]
        if buf and buf[0][0].split("/", 1)[0] != atto:
            svuota()
        if not buf:
            if atto in atti_visti:
                raise SystemExit("atto non contiguo nel CSV: %s" % atto)
            atti_visti.add(atto)
        buf.append([pid, rows, nr])

    cur, rows = None, []
    for row in L:
        p = row[I_P]
        if p != cur:
            if cur is not None:
                gruppo(cur, rows)
                visti.add(hash(cur))
            if hash(p) in visti:
                raise SystemExit("partizione non contigua nel CSV: %s" % p)
            cur, rows = p, []
        rows.append(row)
        nrighe += 1
    if cur is not None:
        gruppo(cur, rows)
    svuota()
    L.chiudi()
    n["V31_intervalli_ingresso"] = nrighe
    if scrivi:
        W.chiudi()
        cx.scritti["nodi_intervallo.csv"] = nuovi
    if R["r4"]:
        WH.chiudi()
        WS.chiudi()
        cx.scritti["archi_ha_intervallo.csv"] = nuovi
        cx.scritti["archi_segue.csv"] = n["V31_SEGUE"]
        n["V31_R4_intervalli_dopo"] = nuovi


def passata_novelle(cx):
    R, E, n = cx.R, cx.E, cx.n
    ev, causante, ev_per_atto = collections.defaultdict(list), {}, collections.defaultdict(list)
    if R["r2"] or R["r5"]:
        L = Lettore(os.path.join(cx.i, "nodi_evento.csv"))
        ix = L.ix
        for row in L:
            ev[row[ix["atto"]]].append((row[ix["id"]], row[ix["data"]], row[ix["originale"]] == "true"))
        L.chiudi()
        L = Lettore(os.path.join(cx.i, "archi_causato_da.csv"))
        for row in L:
            causante[row[0]] = row[1]
        L.chiudi()
        for a, lst in ev.items():
            for eid, d, o in lst:
                if not o and eid in causante:
                    ev_per_atto[a].append((d, causante[eid]))
    L = Lettore(os.path.join(cx.i, "archi_novella.csv"))
    ix = L.ix
    W = Scrittore(
        os.path.join(cx.o, "archi_novella.csv"),
        L.header
        + ["tipo_ricavato", "motivo_auto_modifica", "atto_fonte", "regola", "metodo_atti_fonte", "regole_v31:string[]"],
    )
    ricalcola = R["r4"] or R["r5"] or R["r8"]
    nr = 0
    for row in L:
        nr += 1
        s, e, d, tx = row[ix[":START_ID"]], row[ix[":END_ID"]], row[ix["dal"]], row[ix["testo"]]
        ric = row[ix["ricavato"]] == "true"
        amod = e.split("/", 1)[0]
        tipo_r, motivo, att_f, reg, met_f, regole = "", "", "", "", "", []
        fl = row[ix["flag"]]
        cl = classe_r3(tx, E) if (R["r2"] or R["r3"]) else ""
        if R["r3b"] and cl == E.r3b_classe:
            t3 = norm(tx)
            if e.rsplit("/", 1)[-1].startswith(E.r3b_end) or E.r3b_titolo.match(t3):
                cl3 = E.r3_testo if E.r3_parola.search(t3) else E.r3_senza_parole
            else:
                cl3 = cl if E.r3b_parola.search(E.r3b_togli.sub(" ", t3) if E.r3b_togli else t3) else E.r3_nota_default
            if cl3 != cl:
                regole.append(E.r3b_regola)
                n["V32_R3b_%s_a_%s" % (cl, cl3)] += 1
                cx.ex("R3b", [s, e, d, cl3])
                cl = cl3
        if R["r5"] and ric:
            nt = norm(tx)
            cand = set()
            for m in E.r5_rx.finditer(nt):
                cand |= cx.per_anno_num.get((m.group(3), str(int(m.group(4)))), set())
            w = {}
            for de, x in ev_per_atto.get(amod, ()):
                if x in cand and de and d and de <= d and giorni_fra(de, d) <= E.r5_giorni:
                    w[x] = max(w.get(x, de), de)
            if not w:
                reg = "prossimita_evento_precedente"
            elif s in w:
                reg = "atto_citato_conferma_prossimita"
            elif len(w) == 1:
                att_f, s = s, next(iter(w))
                row[ix[":START_ID"]] = s
                met_f = row[ix["metodo_atti"]]
                row[ix["metodo_atti"]] = E.r5_metodo
                row[ix["finestra"]] = TW.finestra_novella(
                    "evento_precedente_" + w[s], d, {"novelle_finestra": {"giorni": E.r5_giorni}}
                )[1]
                reg = "atto_citato_nel_testo"
                regole.append("R5")
                n["V31_R5_atti_cambiati"] += 1
                cx.ex("R5", [att_f, s, e, d])
            else:
                reg = "atto_citato_ambiguo"
                n["V31_R5_piu_candidati_nessun_cambio"] += 1
            n["V31_R5_regola=" + reg] += 1
        if R["r2"] and s == amod:
            if cl == E.r2_da_r3["corte"]:
                k = "nota_corte_costituzionale"
            elif cl == E.r2_da_r3["decadenza"]:
                k = "nota_decadenza"
            elif d and d <= cx.act_first.get(amod, "0000"):
                k = "pubblicazione_originale"
            elif any((not o) and dd and d and dd <= d and eid not in causante for eid, dd, o in ev.get(amod, ())):
                k = "senza_href"
            else:
                k = "altro"
            motivo = k
            fl = aggiungi(fl, E.r2_flag)
            regole.append("R2")
            n["V31_R2_auto_novelle"] += 1
            n["V31_R2_" + k] += 1
        if R["r3"]:
            tipo_r = cl
            regole.append("R3")
            n["V31_R3_" + cl] += 1
            n["V31_R3_ricavato=%s_%s" % (str(ric).lower(), cl)] += 1
        if R["r4"]:
            t = cx.target[(e, d)]
            if t[2] > 0:
                n["V31_R4_novelle_con_inizio_fuso"] += 1
            if t[0] > t[1]:
                n["V31_R4_novelle_con_inizio_in_discendente_o_antenato_fuso"] += 1
            if (
                ric
                and (("/" not in e) or (e in cx.ends_visti))
                and t[0] > 0
                and t[1] == 0
                and E.r4_flag_novella not in flags(fl)
            ):
                fl = aggiungi(fl, E.r4_flag_novella)
                regole.append("R4")
                n["V31_R4_novelle_senza_cambiamento_nuove"] += 1
        if R["r8"]:
            if not ric:
                if not d:
                    n["V32_R8_fonte_senza_data"] += 1
                elif "/" in e and e not in cx.ends_visti:
                    n["V32_R8_fonte_non_determinabili"] += 1
                elif cx.target[(e, d)][1] == 0 and E.r4_flag_novella not in flags(fl):
                    fl = aggiungi(fl, E.r4_flag_novella)
                    regole.append(E.r8_regola)
                    n["V32_R8_novelle_senza_cambiamento"] += 1
                    cx.ex("R8", [s, e, d])
                else:
                    n["V32_R8_fonte_con_cambiamento"] += 1
        row[ix["flag"]] = fl
        if ricalcola:
            fin = row[ix["finestra"]] or "nessuna"
            cx.nuovi30["NOVELLA_finestra_" + fin] += 1
            if E.r4_flag_novella in flags(fl):
                cx.nuovi30["NOVELLA_senza_cambiamento"] += 1
                cx.nuovi30["NOVELLA_senza_cambiamento_" + fin] += 1
                cx.nuovi30["NOVELLA_senza_cambiamento_%s" % ("annesso" if TW.e_annesso(e) else "corpo")] += 1
        W.riga(row + [tipo_r, motivo, att_f, reg, met_f, SEP.join(sorted(set(regole)))])
    L.chiudi()
    W.chiudi()
    cx.scritti["archi_novella.csv"] = nr
    n["V31_novelle"] = nr


def passata_cita(cx):
    R, E, n = cx.R, cx.E, cx.n
    L = Lettore(os.path.join(cx.i, "archi_cita.csv"))
    ix = L.ix
    W = Scrittore(
        os.path.join(cx.o, "archi_cita.csv"),
        L.header + ["stato_fonte", "ricavato:boolean", "regole_v31:string[]", "causa_non_risolta_fonte"],
    )
    nr = 0
    for row in L:
        nr += 1
        st, dal, ori, e = row[ix["stato"]], row[ix["dal"]], row[ix["origine"]], row[ix[":END_ID"]]
        extra = ["", "", "", ""]
        gr = st == "risolta" or st.startswith(E.r6_prefisso_ripiego)
        if gr and dal and ori in E.r6_origini:
            dest = e.split("/", 1)[0]
            da = cx.data_atto.get(dest)
            if da is None:
                n["V31_R6_destinazione_senza_data"] += 1
            else:
                dd, fonte = da
                futuro = (dd > dal) if fonte == "catalogo" else (int(dd) > int(dal[:4]))
                if futuro:
                    key = "risolta" if st == "risolta" else "ripiego"
                    dv = cx.data_atto.get(E.cc_vecchio)
                    vecchio_ok = (
                        E.cc_vecchio in cx.id_atti
                        and dv is not None
                        and not ((dv[0] > dal) if dv[1] == "catalogo" else (int(dv[0]) > int(dal[:4])))
                    )
                    if st == "risolta" and dest == E.cc_nuovo and vecchio_ok:
                        if not row[ix["destinazione_fonte"]]:
                            cx.d30["CITA_tipo_da_catalogo_data_scritta"] += 1
                        row[ix["destinazione_fonte"]] = row[ix["destinazione_fonte"]] or e
                        row[ix[":END_ID"]] = E.cc_vecchio
                        row[ix["livello"]] = E.cc_livello
                        reg0 = row[ix["regola_destinazione"]]
                        row[ix["regola_destinazione"]] = (reg0 + "+" if reg0 else "") + E.cc_regola
                        extra = ["", "true", "R6", ""]
                        n["V31_R6_codice_civile_1865"] += 1
                        n["V31_R6_codice_civile_1865|origine=" + ori] += 1
                        cx.ex("R6_cc", [row[0], e, dal])
                    else:
                        extra = [st, "true", "R6", row[ix["causa_non_risolta"]]]
                        row[ix["stato"]] = E.r6_stato
                        cx.stato_delta[st] -= 1
                        cx.stato_delta[E.r6_stato] += 1
                        if row[ix["causa_non_risolta"]]:
                            cx.d30["CITA_causa_" + row[ix["causa_non_risolta"]]] -= 1
                            n["V31_R6_causa_fonte_conservata"] += 1
                        cx.d30["CITA_causa_" + E.r6_causa] += 1
                        row[ix["causa_non_risolta"]] = E.r6_causa
                        reg0 = row[ix["regola_destinazione"]]
                        row[ix["regola_destinazione"]] = (reg0 + "+" if reg0 else "") + E.r6_regola
                        n["V31_R6_anacronistiche"] += 1
                        n["V31_R6_anacronistiche_%s" % key] += 1
                        n["V31_R6_anacronistiche|origine=" + ori] += 1
                        n["V31_R6_anacronistiche|data=" + fonte] += 1
                        if st == "risolta" and dest == E.cc_nuovo:
                            n["V31_R6_anacronistiche_codice_civile_prima_del_1865"] += 1
                        cx.ex("R6", [row[0], e, dal, dd])
        W.riga(row + extra)
    L.chiudi()
    W.chiudi()
    cx.scritti["archi_cita.csv"] = nr


def passata_modifica(cx):
    n = cx.n
    L = Lettore(os.path.join(cx.i, "archi_modifica.csv"))
    W = Scrittore(os.path.join(cx.o, "archi_modifica.csv"), L.header)
    nr = 0
    tolte = []
    for row in L:
        if row[0] == row[1]:
            tolte.append(row)
            n["V31_R2_modifica_auto_rimosse"] += 1
            continue
        W.riga(row)
        nr += 1
    L.chiudi()
    W.chiudi()
    cx.scritti["archi_modifica.csv"] = nr
    cx.audit["R2_modifica_auto_rimosse"] = tolte
    cx.d30["MODIFICA"] -= len(tolte)


def passata_atti(cx):
    R, E, n = cx.R, cx.E, cx.n
    L = Lettore(os.path.join(cx.i, "nodi_atto.csv"))
    ix = L.ix
    W = Scrittore(
        os.path.join(cx.o, "nodi_atto.csv"),
        L.header + ["data_atto:date", "conflitto_decaduto_abrogato:boolean", "regole_v31:string[]"],
    )
    nr = 0
    for row in L:
        nr += 1
        extra = ["", "", ""]
        i = row[ix["id"]]
        if R["r6"]:
            da = cx.data_atto.get(i)
            if da and da[1] == "catalogo":
                extra[0] = da[0]
        a = cx.A.get(i)
        if R["r1"] and a and a[0] > 0 and a[1] == a[0]:
            n["V31_R1_atti_interamente_decaduti"] += 1
            if row[ix["stato_vigenza_ricavato"]]:
                extra[1] = "true"
                n["V31_R1_conflitto_decaduto_con_stato_ricavato=" + row[ix["stato_vigenza_ricavato"]]] += 1
            else:
                row[ix["stato_vigenza_ricavato"]] = E.r1_stato
                row[ix["data_stato_ricavato"]] = a[3]
                row[ix["regola_stato_ricavato"]] = E.r1_regola
                row[ix["ricavato"]] = "true"
                extra[2] = "R1" + (SEP + E.r1b_regola if a[4] else "")
                n["V31_R1_atti_stato_ricavato_decaduto"] += 1
        if R["r1"] and a and a[2] > 0:
            n["V31_R1_atti_coinvolti"] += 1
        W.riga(row + extra)
    L.chiudi()
    W.chiudi()
    cx.scritti["nodi_atto.csv"] = nr


def verifica_uscita(cx):
    R, E = cx.R, cx.E
    v = collections.Counter()
    if R["r4"]:
        L = Lettore(os.path.join(cx.o, "nodi_intervallo.csv"))
        ix = L.ix
        prec = None
        for row in L:
            v["intervalli"] += 1
            k = (row[ix["partizione"]], row[ix["impronta"]], row[ix["rubrica"]], row[ix["stato"]])
            if prec is not None and prec[0] == k:
                if contigui(prec[1], row, ix["al"], ix["dal"]):
                    v["coppie_consecutive_identiche"] += 1
                else:
                    v["coppie_con_buco"] += 1
            prec = (k, row)
        L.chiudi()
        for f, c in (("archi_ha_intervallo.csv", "ha_intervallo"), ("archi_segue.csv", "segue")):
            L = Lettore(os.path.join(cx.o, f))
            v[c] = sum(1 for _ in L)
            L.chiudi()
    if R["r0"] or R["r1b"]:
        L = Lettore(os.path.join(cx.o, "nodi_intervallo.csv"))
        ix = L.ix
        I_FL, I_ST, I_IMP, I_DAL = ix["flag"], ix["stato"], ix["impronta"], ix["dal"]

        def k_r0(righe):
            gem = {(r[I_IMP], r[I_DAL]) for r in righe if E.r0_flag_sostituito not in flags(r[I_FL])}
            for r in righe:
                if (
                    E.r0_flag_sostituito in flags(r[I_FL])
                    and (r[ix["testo"]].strip() or r[ix["rubrica"]].strip())
                    and (r[I_IMP], r[I_DAL]) in gem
                ):
                    v["r0_z1_con_gemello"] += 1
                    v["r0_z1_con_gemello_ancora_z1"] += int(r[I_ST] == E.r0_stato_sostituito)
                    v["r0_duplicati_con_gemello_scritto"] += int(
                        r[I_ST] == E.r0_stato
                        and bool(r[ix["gemello"]])
                        and r[ix["stato_fonte"]] == E.r0_stato_sostituito
                    )

        buf, atto = [], None
        for row in L:
            if (
                R["r1b"]
                and E.r1b_regola in flags(row[ix["regole_v31"]])
                and row[I_ST] == E.r1_stato
                and row[ix["stato_fonte"]]
            ):
                v["r1b_decaduti"] += 1
            if R["r0"]:
                a = row[ix["partizione"]].split("/", 1)[0]
                if a != atto:
                    k_r0(buf)
                    buf, atto = [], a
                buf.append(row)
        if R["r0"]:
            k_r0(buf)
        L.chiudi()
    if R["r8"]:
        L = Lettore(os.path.join(cx.o, "archi_novella.csv"))
        ix = L.ix
        for row in L:
            if E.r8_regola in flags(row[ix["regole_v31"]]):
                v["r8_flag"] += int(E.r4_flag_novella in flags(row[ix["flag"]]) and row[ix["ricavato"]] == "false")
        L.chiudi()
    if R["r6"]:
        L = Lettore(os.path.join(cx.o, "archi_cita.csv"))
        ix = L.ix
        for row in L:
            st, dal, ori = row[ix["stato"]], row[ix["dal"]], row[ix["origine"]]
            if (st == "risolta" or st.startswith(E.r6_prefisso_ripiego)) and dal and ori in E.r6_origini:
                da = cx.data_atto.get(row[ix[":END_ID"]].split("/", 1)[0])
                if da and ((da[0] > dal) if da[1] == "catalogo" else (int(da[0]) > int(dal[:4]))):
                    v["cita_risolte_verso_il_futuro"] += 1
        L.chiudi()
    if R["r2"]:
        L = Lettore(os.path.join(cx.o, "archi_modifica.csv"))
        v["modifica_auto_dopo"] = sum(1 for row in L if row[0] == row[1])
        L.chiudi()
        L = Lettore(os.path.join(cx.o, "archi_novella.csv"))
        ix = L.ix
        for row in L:
            if row[ix[":START_ID"]] == row[ix[":END_ID"]].split("/", 1)[0] and E.r2_flag not in flags(row[ix["flag"]]):
                v["auto_novelle_senza_flag"] += 1
        L.chiudi()
    return dict(v)


def applica(csv_in, out, regole, E, catalogo):
    cx = Contesto(csv_in, out, regole, E, catalogo)
    pre_atti(cx)
    if regole["r4"] or regole["r8"]:
        chiavi_novelle(cx)
    if regole["r0"] or regole["r1"] or regole["r2"] or regole["r4"] or regole["r8"]:
        passata_intervalli(cx)
    if regole["r2"] or regole["r3"] or regole["r4"] or regole["r5"] or regole["r8"]:
        passata_novelle(cx)
    if regole["r2"]:
        passata_modifica(cx)
    if regole["r6"]:
        passata_cita(cx)
    if regole["r1"] or regole["r6"]:
        passata_atti(cx)
    return cx


def esegui(csv_in, out, config, codice="", commit="", verifica_sha=True, ambiente=None, catalogo=""):
    mp = os.path.join(csv_in, "MANIFEST.json")
    if not os.path.exists(mp):
        raise SystemExit("MANIFEST.json assente in %s" % csv_in)
    man = json.load(open(mp, encoding="utf-8"))
    if "correggi" in man:
        raise SystemExit("ingresso gia' corretto (MANIFEST con la chiave correggi): doppia applicazione rifiutata")
    if os.path.exists(out) and os.listdir(out):
        raise SystemExit("cartella di uscita non vuota: %s" % out)
    regole, esp = leggi_regole(config, ambiente)
    regole = {**{r: False for r in REGOLE_V32}, **regole}
    accese = [r for r in REGOLE + REGOLE_V32 if regole[r]]
    espr, sha_esp = carica_espressioni(esp, codice)
    if accese and espr is None:
        raise SystemExit("regole accese ma file delle espressioni non indicato (regole.espressioni)")
    nomi = sorted(man["csv"])
    for n in nomi:
        if not os.path.exists(os.path.join(csv_in, n)):
            raise SystemExit("file del manifest assente: %s" % n)
    presenti = sorted(x for x in os.listdir(csv_in) if x.endswith(".csv"))
    if presenti != nomi:
        raise SystemExit("i file .csv non sono quelli del manifest: %s" % sorted(set(presenti) ^ set(nomi)))
    if verifica_sha:
        for n in nomi:
            if sha256_file(os.path.join(csv_in, n)) != man["csv"][n]:
                raise SystemExit("sha256 diverso dal manifest: %s" % n)
    E = Espressioni(espr, regole) if accese else None
    os.makedirs(out, exist_ok=True)
    cx = applica(csv_in, out, regole, E, catalogo) if accese else None
    scritti = cx.scritti if cx else {}
    copiati = 0
    for n in nomi:
        if n in scritti:
            continue
        a, b = os.path.join(csv_in, n), os.path.join(out, n)
        shutil.copyfile(a, b)
        copiati += 1
    nuovo = dict(man)
    nuovo["csv"] = dict(man["csv"])
    nuovo["conteggi"] = dict(man["conteggi"])
    cont = dict(cx.n) if cx else {}
    ver = verifica_uscita(cx) if cx else {}
    if regole["r4"]:
        nuovo["conteggi"]["Intervallo"] = cx.scritti["nodi_intervallo.csv"]
        nuovo["conteggi"]["HA_INTERVALLO"] = cx.scritti["archi_ha_intervallo.csv"]
        nuovo["conteggi"]["SEGUE"] = cx.scritti["archi_segue.csv"]
        if (
            ver.get("intervalli") != nuovo["conteggi"]["Intervallo"]
            or ver.get("ha_intervallo") != ver.get("intervalli")
            or ver.get("segue") != nuovo["conteggi"]["SEGUE"]
            or ver.get("coppie_consecutive_identiche")
        ):
            raise SystemExit("verifica dell'uscita rossa (R4): %s" % ver)
    if regole["r0"] and (
        ver.get("r0_z1_con_gemello_ancora_z1")
        or ver.get("r0_duplicati_con_gemello_scritto", 0) != cont.get("V32_R0_duplicati", 0)
        or ver.get("r0_z1_con_gemello", 0)
        != cont.get("V32_R0_duplicati", 0)
        + sum(v for k, v in cont.items() if k.startswith("V32_R0_con_gemello_stato_diverso="))
    ):
        raise SystemExit("verifica dell'uscita rossa (R0): %s" % ver)
    if regole["r1b"] and ver.get("r1b_decaduti", 0) != cont.get("V32_R1b_intervalli", 0):
        raise SystemExit("verifica dell'uscita rossa (R1b): %s" % ver)
    if regole["r8"] and ver.get("r8_flag", 0) != cont.get("V32_R8_novelle_senza_cambiamento", 0):
        raise SystemExit("verifica dell'uscita rossa (R8): %s" % ver)
    if regole["r6"] and ver.get("cita_risolte_verso_il_futuro"):
        raise SystemExit("verifica dell'uscita rossa (R6): %s" % ver)
    if regole["r2"] and (ver.get("auto_novelle_senza_flag") or ver.get("modifica_auto_dopo")):
        raise SystemExit("verifica dell'uscita rossa (R2): %s" % ver)
    superati = {}
    if cx:
        if cx.nuovi30:
            nuove = cont.get("V31_R4_novelle_senza_cambiamento_nuove", 0) + cont.get(
                "V32_R8_novelle_senza_cambiamento", 0
            )
            if (regole["r4"] or regole["r8"]) and cx.nuovi30["NOVELLA_senza_cambiamento"] != man["conteggi"][
                "NOVELLA_senza_cambiamento"
            ] + nuove:
                raise SystemExit(
                    "contatori NOVELLA incoerenti: ricalcolato %d, atteso %d + %d"
                    % (cx.nuovi30["NOVELLA_senza_cambiamento"], man["conteggi"]["NOVELLA_senza_cambiamento"], nuove)
                )
            if sum(v for k, v in cx.nuovi30.items() if k.startswith("NOVELLA_finestra_")) != man["conteggi"]["NOVELLA"]:
                raise SystemExit("contatori NOVELLA_finestra non sommano a NOVELLA")
            for k in [
                k
                for k in man["conteggi"]
                if k.startswith("NOVELLA_finestra_") or k.startswith("NOVELLA_senza_cambiamento")
            ]:
                if k not in cx.nuovi30 and k != "NOVELLA_senza_cambiamento_nessuna":
                    cx.nuovi30[k] = 0
                if k == "NOVELLA_senza_cambiamento_nessuna" and k not in cx.nuovi30:
                    cx.nuovi30[k] = 0
            for k, v in cx.nuovi30.items():
                if man["conteggi"].get(k) != v:
                    superati[k] = man["conteggi"].get(k)
                nuovo["conteggi"][k] = v
        for k, dv in cx.d30.items():
            if dv:
                superati.setdefault(k, man["conteggi"].get(k))
                nuovo["conteggi"][k] = man["conteggi"].get(k, 0) + dv
                if nuovo["conteggi"][k] < 0:
                    raise SystemExit("contatore ricalcolato negativo: %s = %d" % (k, nuovo["conteggi"][k]))
        if cx.stato_delta:
            cps = dict(man["citazioni_per_stato"])
            for k, dv in cx.stato_delta.items():
                cps[k] = cps.get(k, 0) + dv
            nuovo["citazioni_per_stato"] = {k: v for k, v in cps.items() if v}
    for n in scritti:
        nuovo["csv"][n] = sha256_file(os.path.join(out, n))
    nuovo["correggi"] = {
        "commit": commit,
        "config_sha256": sha256_file(config),
        "espressioni_sha256": sha_esp,
        "manifest_ingresso_sha256": sha256_file(mp),
        "regole": {r: int(regole[r]) for r in REGOLE + REGOLE_V32},
        "contatori": cont,
        "verifica_uscita": ver,
        "file_copiati": copiati,
        "file_scritti": sorted(scritti),
        "conteggi_esporta_superati": superati,
    }
    json.dump(nuovo, open(os.path.join(out, "MANIFEST.json"), "w", encoding="utf-8"), indent=1)
    if cx:
        json.dump(
            {
                "contatori": cont,
                "verifica_uscita": ver,
                "conteggi_esporta_superati": superati,
                "esempi": cx.esempi,
                **cx.audit,
            },
            open(os.path.join(out, "AUDIT_correggi.json"), "w", encoding="utf-8"),
            indent=1,
            ensure_ascii=False,
        )
    return nuovo


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--codice", default="")
    ap.add_argument("--commit", default="")
    ap.add_argument("--catalogo", default=os.environ.get("CFG_INGRESSI_CATALOGO", ""))
    ap.add_argument("--no-verifica-sha", dest="verifica", action="store_false")
    a = ap.parse_args(argv)
    m = esegui(a.csv, a.out, a.config, a.codice, a.commit, a.verifica, catalogo=a.catalogo)
    print(json.dumps({"correggi": m["correggi"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
