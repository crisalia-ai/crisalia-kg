"""Builds the CSV files for neo4j-admin import from the per-act histories."""

import argparse
import collections
import csv
import glob
import gzip
import hashlib
import json
import os
import sys
import time

SEP = "\u001f"


def carica(dir_, con_nome=False):
    for f in sorted(glob.glob(dir_ + "/*.json.gz")):
        with gzip.open(f, "rt", encoding="utf-8") as g:
            s = json.load(g)
        yield (f, s) if con_nome else s


def _arr(x):
    return SEP.join(str(v) for v in (x or []) if v is not None)


def _ricavata(r):
    if not r:
        return ["", "", "", ""]
    return [
        r.get("data_abrogazione_ricavata") or "",
        r.get("abrogato_da_ricavato") or "",
        r.get("regola_data_ricavata") or "",
        _arr("%s|%s" % (x.get("dal") or "", x.get("abrogato_da") or "") for x in r.get("abrogazioni_successive") or []),
    ]


def _conversione(r):
    if not r or not r.get("abrogante_conversione"):
        return ["", "false", ""]
    return [
        r["abrogante_conversione"],
        str(bool(r.get("abrogante_da_conversione"))).lower(),
        r.get("regola_abrogante_conversione") or "",
    ]


DENOMINAZIONI_DECRETO_LEGGE = ("DECRETO-LEGGE", "DECRETO-LEGGE LUOGOTENENZIALE", "REGIO DECRETO-LEGGE")


def indice_decreti_legge(righe, S):
    idx = collections.defaultdict(list)
    for r_c in righe:
        d_c = r_c.get("denominazione") or ""
        da = (r_c.get("data_atto") or "").strip()
        nu = (r_c.get("numero") or "").strip()
        if d_c not in DENOMINAZIONI_DECRETO_LEGGE or len(da) != 8 or not da.isdigit():
            continue
        try:
            i_c = S.id_canonico(S.tipo_id(d_c), da, nu)
        except (ValueError, TypeError):
            i_c = None
        if i_c:
            idx[(int(da[6:8]), int(da[4:6]), nu)].append((d_c, "%s-%s-%s" % (da[:4], da[4:6], da[6:8]), i_c))
    return idx


def decreto_legge_del_catalogo(dc, data_abr, idx):
    la = int(dc["legge"].split("-")[1])
    anni = {dc["anno"]} if dc.get("anno") else {la, la - 1}
    c = [x for x in idx.get((dc["giorno"], dc["mese"], dc["numero"]), []) if int(x[1][:4]) in anni]
    if not dc.get("anno") and data_abr:
        c = [x for x in c if x[1] <= data_abr]
    stesso = [x for x in c if x[0] == dc["sottotipo"]]
    base = "anno_scritto" if dc.get("anno") else "anno_dal_catalogo"
    if len(stesso) == 1:
        return stesso[0][2], "decreto_legge_convertito_%s" % base
    if not stesso and len(c) == 1:
        return c[0][2], "decreto_legge_convertito_%s_altro_tipo" % base
    return None, "decreto_legge_non_univoco_%d_candidati" % (len(stesso) or len(c))


def risolvi_conversione(r, idx):
    if not r:
        return r
    r = dict(r)
    dc = r.get("decreto_convertito")
    if dc:
        id_, reg = decreto_legge_del_catalogo(dc, r.get("data_abrogazione_ricavata"), idx)
        r["abrogante_conversione"] = dc["legge"]
        r["regola_abrogante_conversione"] = reg
        r["abrogante_da_conversione"] = id_ is None
        if id_:
            r["abrogato_da_ricavato"] = id_
    succ = []
    for x in r.get("abrogazioni_successive") or []:
        x = dict(x)
        if x.get("decreto_convertito"):
            id_, reg = decreto_legge_del_catalogo(x["decreto_convertito"], x.get("dal"), idx)
            x["abrogante_conversione"] = x["decreto_convertito"]["legge"]
            x["abrogante_da_conversione"] = id_ is None
            if id_:
                x["abrogato_da"] = id_
        succ.append(x)
    r["abrogazioni_successive"] = succ
    return r


def data_atto_del_catalogo(righe, S):
    d = {}
    for r_c in righe:
        t_c = S.tipo_id(r_c.get("denominazione") or "")
        da = (r_c.get("data_atto") or "").strip()
        if not t_c or len(da) != 8 or not da.isdigit():
            continue
        try:
            i_c = S.id_canonico(t_c, da, (r_c.get("numero") or "").strip())
        except (ValueError, TypeError):
            i_c = None
        if i_c:
            iso = "%s-%s-%s" % (da[:4], da[4:6], da[6:8])
            if i_c not in d or iso < d[i_c]:
                d[i_c] = iso
    return d


def data_prima_dell_abrogante(r, data_di):
    if (
        not r
        or not r.get("data_abrogazione_ricavata")
        or not r.get("abrogato_da_ricavato")
        or r.get("abrogante_da_conversione")
    ):
        return r
    ab = r["abrogato_da_ricavato"]
    rif = data_di.get(ab)
    if not rif:
        p = ab.split("-")
        if len(p) < 2 or not p[1].isdigit():
            return r
        rif = "%s-01-01" % p[1]
    d = r["data_abrogazione_ricavata"]
    if d >= rif:
        return r
    r = dict(r)
    r["data_abrogazione_ricavata_fonte"] = d
    r["motivo_data_ricavata"] = "data %s (regola %s) prima della data dell'atto abrogante %s (%s)" % (
        d,
        r.get("regola_data_ricavata") or "",
        ab,
        rif,
    )
    r["data_abrogazione_ricavata"] = None
    r["regola_data_ricavata"] = "non_ricavabile_data_prima_dell_abrogante"
    return r


def rinomina(s, nuovo):
    vecchio = s["atto"]
    mio = lambda x: x == vecchio or (isinstance(x, str) and x.startswith(vecchio + "/"))
    nuovo_di = lambda x: nuovo + x[len(vecchio) :] if mio(x) else x
    s["atto"] = nuovo
    s["partizioni"] = {nuovo_di(k): dict(P, padre=nuovo_di(P["padre"])) for k, P in s["partizioni"].items()}
    for e in s["eventi"]:
        if e.get("originale"):
            e["atto"] = nuovo_di(e["atto"])
    for nv in s["novelle"]:
        nv["partizione"] = nuovo_di(nv["partizione"])
    for c in s["citazioni"]:
        c["partizione"] = nuovo_di(c["partizione"])
    s["allegati_non_letti"] = {nuovo_di(k): v for k, v in (s.get("allegati_non_letti") or {}).items()}
    if s.get("annessi_abrogati"):
        s["annessi_abrogati"] = [nuovo_di(x) for x in s["annessi_abrogati"]]
    if s.get("annessi_dettaglio"):
        s["annessi_dettaglio"] = {nuovo_di(k): v for k, v in s["annessi_dettaglio"].items()}
    return s


def esporta(a):
    if a.src:
        sys.path.insert(0, a.src)
    from ricerca_normattiva import cita_ripetuti as CR
    from ricerca_normattiva import storicizza as S
    from ricerca_normattiva import time_config as TW

    cfg_w5 = TW.carica()
    cont_w5 = collections.Counter()
    data_di = {}
    camp = {}
    if a.campione:
        righe_c = [l for l in open(a.campione, encoding="utf-8") if not l.startswith("#")]
        camp = {r["codice"] + "|" + r["tipo"] + "|" + r["anno"]: r for r in csv.DictReader(righe_c, delimiter="\t")}
    storici, duplicati, visti, primo = [], [], set(), {}
    for f, s_ in carica(a.storici, con_nome=True):
        k = os.path.basename(f)[:-8]
        p_k = k.split("_")
        tp, an = "_".join(p_k[:-2]), p_k[-2]
        if s_["atto"] in visti:
            canon = s_["atto"]
            nuovo = "%s~%s" % (canon, s_["codice"])
            if nuovo in visti:
                raise SystemExit("id disambiguato ripetuto: %s" % nuovo)
            p = primo[canon]
            r1 = camp.get("%s|%s|%s" % (s_["codice"], tp, an)) or {}
            r0 = camp.get(p[1]) or {}
            duplicati.append(
                {
                    "chiave": k,
                    "id_canonico": canon,
                    "id": nuovo,
                    "codice": s_["codice"],
                    "primo": p[0],
                    "data_atto": r1.get("data_atto"),
                    "gu": r1.get("gu"),
                    "data_atto_primo": r0.get("data_atto"),
                    "gu_primo": r0.get("gu"),
                    "classe": (
                        "stessa data e GU"
                        if (r1.get("data_atto"), r1.get("gu")) == (r0.get("data_atto"), r0.get("gu"))
                        else (
                            "stessa data, GU diversa" if r1.get("data_atto") == r0.get("data_atto") else "data diversa"
                        )
                    ),
                }
            )
            s_ = rinomina(s_, nuovo)
        else:
            primo[s_["atto"]] = (k, "%s|%s|%s" % (s_["codice"], tp, an))
        visti.add(s_["atto"])
        data_di[s_["atto"]] = (camp.get("%s|%s|%s" % (s_["codice"], tp, an)) or {}).get("data_atto")
        storici.append(s_)
    from ricerca_normattiva import annessi_data as AD

    eiv_ = AD.leggi_eiv(a.eiv) if getattr(a, "eiv", "") else AD.eiv_da_storici(storici)
    cont_ann, righe_ann = AD.risolvi_date_annessi(storici, eiv_)
    os.makedirs(a.out, exist_ok=True)
    if righe_ann:
        cols_ann = [
            "atto",
            "partizione",
            "abrogante",
            "dal_prima",
            "dal_dopo",
            "fonte_data",
            "esito",
            "figli_spostati",
            "figli_non_spostati",
        ]
        with open("%s/../ANNESSI_DATE.tsv" % a.out, "w", encoding="utf-8") as f_ann:
            f_ann.write("\t".join(cols_ann) + "\n")
            for r_ann in righe_ann:
                f_ann.write("\t".join(str(r_ann[c] if r_ann[c] is not None else "") for c in cols_ann) + "\n")
    from ricerca_normattiva import controllo_k

    controllo_k.esegui(storici, "%s/../K_ATTI.tsv" % a.out, getattr(a, "k_dichiarati", ""))
    W = {}

    def w(nome, intest):
        if nome not in W:
            f = open("%s/%s.csv" % (a.out, nome), "w", encoding="utf-8", newline="")
            W[nome] = (f, csv.writer(f))
            W[nome][1].writerow(intest)
        return W[nome][1]

    letti = {s["atto"] for s in storici}
    tutte_le_partizioni = {pid for s in storici for pid in s["partizioni"]}
    annessi = {k for s in storici for k in (s.get("allegati_non_letti") or {})}
    nel_catalogo = set()
    for r_c in camp.values():
        t_c = S.tipo_id(r_c.get("denominazione") or "")
        try:
            i_c = (
                S.id_canonico(t_c, r_c.get("data_atto") or "", (r_c.get("numero") or "").strip())
                if t_c and r_c.get("data_atto")
                else None
            )
        except (ValueError, TypeError):
            i_c = None
        if i_c:
            nel_catalogo.add(i_c)
    idx_dl = indice_decreti_legge(camp.values(), S)
    data_cat = data_atto_del_catalogo(camp.values(), S)
    part_di = collections.defaultdict(list)
    for s in storici:
        part_di[s["atto"]] = list(s["partizioni"])
    coda_di = {}
    per_an = collections.defaultdict(list)
    for x in letti:
        pz = x.split("~")[0].split("-")
        if len(pz) == 3:
            per_an[(pz[1], pz[2])].append(x)
    per_num = TW.indice_per_numero(letti)

    def in_contenitore(x, sotto):
        if x not in coda_di:
            ix = collections.defaultdict(list)
            for pid in part_di.get(x, []):
                seg = pid[len(x) + 1 :].split("/")
                for k in range(1, len(seg)):
                    ix["/".join(seg[k:])].append(pid)
            coda_di[x] = ix
        return coda_di[x].get(sotto, [])

    stub = set()
    na = w(
        "nodi_atto",
        [
            "id:ID",
            ":LABEL",
            "codice",
            "stato_vigenza",
            "data_abrogazione",
            "abrogato_da",
            "n_versioni:long",
            "verde_storico:boolean",
            "letto:boolean",
            "osservato_fino_al",
            "id_canonico",
            "disambiguato:boolean",
            "data_abrogazione_ricavata",
            "abrogato_da_ricavato",
            "regola_data_ricavata",
            "abrogazioni_successive:string[]",
            "lettura",
            "abrogante_conversione",
            "abrogante_da_conversione:boolean",
            "regola_abrogante_conversione",
            "data_abrogazione_ricavata_fonte",
            "motivo_data_ricavata",
            "ricavato:boolean",
            "stato_vigenza_ricavato",
            "data_stato_ricavato",
            "regola_stato_ricavato",
            "abrogato_da_corretto",
            "abrogato_da_ricavato_corretto",
            "regola_abrogato_da_corretto",
            "data_conferma_abrogazione:date",
        ],
    )
    dis = {d["id"]: d["id_canonico"] for d in duplicati}
    npart = w("nodi_partizione", ["id:ID", ":LABEL", "atto", "tipo", "num", "etichetta"])
    niv = w(
        "nodi_intervallo",
        [
            "id:ID",
            ":LABEL",
            "partizione",
            "dal:date",
            "al:date",
            "stato",
            "flag:string[]",
            "rubrica",
            "testo",
            "impronta",
            "dopo_non_letto:boolean",
            "motivo_fine",
            "dal_ricavato:date",
            "regola_dal_ricavato",
            "ricavato:boolean",
            "anno_atto:int",
            "regola_anno_atto",
        ],
    )
    nev = w(
        "nodi_evento",
        [
            "id:ID",
            ":LABEL",
            "atto",
            "data:date",
            "originale:boolean",
            "data_fonte",
            "flag:string[]",
            "data_ricavata:date",
            "regola_data_ricavata",
            "ricavato:boolean",
            "anno_atto:int",
            "regola_anno_atto",
            "non_prima_del:date",
        ],
    )
    rc = w("archi_contiene", [":START_ID", ":END_ID", ":TYPE"])
    rhi = w("archi_ha_intervallo", [":START_ID", ":END_ID", ":TYPE"])
    rse = w("archi_segue", [":START_ID", ":END_ID", ":TYPE"])
    rev = w("archi_evento", [":START_ID", ":END_ID", ":TYPE"])
    rca = w("archi_causato_da", [":START_ID", ":END_ID", ":TYPE"])
    rno = w(
        "archi_novella",
        [
            ":START_ID",
            ":END_ID",
            ":TYPE",
            "dal:date",
            "tipo",
            "disposto",
            "metodo_atti",
            "testo",
            "ricavato:boolean",
            "finestra",
            "flag:string[]",
        ],
    )
    novelle_righe = collections.Counter()
    rab = w(
        "archi_abrogato_da",
        [
            ":START_ID",
            ":END_ID",
            ":TYPE",
            "data:date",
            "origine",
            "fonti:string[]",
            "abrogante_conversione",
            "abrogante_corretto",
            "regola_abrogante_corretto",
            "ricavato:boolean",
            "abrogante_dubbio:boolean",
            "motivo_abrogante_dubbio",
        ],
    )
    rmo = w(
        "archi_modifica",
        [":START_ID", ":END_ID", ":TYPE", "n:long", "tipi:string[]", "disposto:string[]", "frammenti:string[]"],
    )
    rmr = w("archi_modifica_ricavata", [":START_ID", ":END_ID", ":TYPE", "ricavato:boolean", "motivo", "regola"])
    coppie_mod = {}
    coppie_href = set()
    sd = csv.writer(
        open("%s/../novelle_senza_destinazione.tsv" % a.out, "w", encoding="utf-8", newline=""), delimiter="	"
    )
    sd.writerow(["atto", "partizione_assente", "dal"])
    rci = w(
        "archi_cita",
        [
            ":START_ID",
            ":END_ID",
            ":TYPE",
            "livello",
            "stato",
            "riferimento",
            "forma",
            "dal:date",
            "al:date",
            "assegnazione",
            "candidati:string[]",
            "origine",
            "motivo_da_atto",
            "origine_testo",
            "regola_destinazione",
            "causa_non_risolta",
            "nel_catalogo",
            "interna:boolean",
            "destinazione_fonte",
            "candidato_tipo_diverso",
        ],
    )
    rcam = w(
        "archi_cita_ambigua",
        [
            ":START_ID",
            ":END_ID",
            ":TYPE",
            "livello",
            "riferimento",
            "forma",
            "dal:date",
            "al:date",
            "candidati:string[]",
            "origine",
            "motivo_da_atto",
            "origine_testo",
            "interna:boolean",
        ],
    )
    namb = w("nodi_ambiguo", ["id:ID", ":LABEL", "destinazione_canonica", "candidati:string[]"])
    nal = w(
        "nodi_allegato",
        [
            "id:ID",
            ":LABEL",
            "atto",
            "sezione",
            "attachment:string[]",
            "n_versioni:long",
            "dal:date",
            "al:date",
            "letto:boolean",
            "con_testo:boolean",
            "motivo_senza_testo",
            "classe_testo",
            "tipo_testo",
            "n_parole:long",
            "versione_testo:long",
            "testo",
        ],
    )
    rha = w("archi_ha_allegato", [":START_ID", ":END_ID", ":TYPE"])
    n = collections.Counter()
    mod = collections.defaultdict(lambda: {"n": 0, "tipi": set(), "disposto": set(), "fr": set()})
    for s in storici:
        aid = s["atto"]
        v = s.get("vigenza_atto") or {}
        con_part = bool(s["partizioni"])
        r_ = risolvi_conversione(s.get("vigenza_ricavata"), idx_dl)
        r_ = data_prima_dell_abrogante(r_, data_cat)
        n["Atto_data_ricavata_prima_dell_abrogante"] += 1 if (r_ or {}).get("data_abrogazione_ricavata_fonte") else 0
        r_ = TW.effetto_prima_dell_abrogante(r_, data_cat, cfg_w5)
        n["Atto_data_effetto_prima_dell_abrogante"] += 1 if (r_ or {}).get("ricavato_data") else 0
        causanti = {e["atto"] for e in s["eventi"] if e["atto"] and not e["originale"]}
        corr_ab = {}
        for ab0 in (v.get("abrogato_da"), (r_ or {}).get("abrogato_da_ricavato")):
            c0, reg0, _es0 = (
                TW.abrogante_effettivo(ab0, causanti, letti, per_num, cfg_w5) if con_part else (None, "", "")
            )
            if c0:
                corr_ab[ab0] = (c0, reg0)
        if con_part and v.get("stato") == "abrogato" and v.get("abrogato_da"):
            regio_ = (corr_ab.get(v["abrogato_da"]) or ("", ""))[1] == cfg_w5["abrogante_regio"]["regola"]
            n["Atto_abrogante_senza_evento_v2"] += int(v["abrogato_da"] not in causanti)
            n["Atto_abrogante_regio_da_evento"] += int(regio_)
            n["Atto_abrogante_senza_evento"] += int(v["abrogato_da"] not in causanti and not regio_)
        st_pre = TW.stato_ricavato_atto(s, v, con_part, cfg_w5)
        TW.correggi_partizioni(s, TW.data_effettiva(v, r_, con_part), cfg_w5, cont_w5)
        st_ric = TW.stato_ricavato_atto(s, v, con_part, cfg_w5, dopo_correzione=not st_pre)
        n["Atto_stato_ricavato_abrogato_fonte"] += int(bool(st_pre))
        d_stato, d_conf = TW.data_stato_e_conferma(st_ric, cfg_w5)
        n["Atto_data_conferma_abrogazione"] += int(bool(d_conf))
        n["Atto_stato_ricavato_abrogato"] += int(bool(st_ric))
        na.writerow(
            [
                aid,
                "Atto",
                s["codice"],
                (v.get("stato") or "vigente") if con_part else "",
                v.get("data_abrogazione") or "",
                v.get("abrogato_da") or "",
                len(s["versioni"]),
                str(bool(s["verde"])).lower(),
                str(con_part).lower(),
                s["osservato_fino_al"],
                dis.get(aid, aid),
                str(aid in dis).lower(),
            ]
            + _ricavata(r_)
            + ["letta" if con_part else "nessuna_versione_letta"]
            + _conversione(r_)
            + [(r_ or {}).get("data_abrogazione_ricavata_fonte") or "", (r_ or {}).get("motivo_data_ricavata") or ""]
            + [
                str(bool((r_ or {}).get("ricavato_data") or st_ric or corr_ab)).lower(),
                st_ric[0] if st_ric else "",
                d_stato,
                st_ric[2] if st_ric else "",
                (corr_ab.get(v.get("abrogato_da")) or ("", ""))[0],
                (corr_ab.get((r_ or {}).get("abrogato_da_ricavato")) or ("", ""))[0],
                (corr_ab.get(v.get("abrogato_da")) or corr_ab.get((r_ or {}).get("abrogato_da_ricavato")) or ("", ""))[
                    1
                ],
                d_conf,
            ]
        )
        n["Atto"] += 1
        n["Atto_nessuna_versione_letta"] += 0 if con_part else 1
        abr = collections.OrderedDict()
        r_ = r_ or {}
        conv = {}
        if r_.get("abrogante_conversione") and not r_.get("abrogante_da_conversione"):
            conv[r_["abrogante_conversione"]] = r_["abrogato_da_ricavato"]
        for su in r_.get("abrogazioni_successive") or []:
            if su.get("abrogante_conversione") and not su.get("abrogante_da_conversione"):
                conv.setdefault(su["abrogante_conversione"], su["abrogato_da"])
        legge_di = {}
        if v.get("stato") == "abrogato" and v.get("abrogato_da"):
            a_v = conv.get(v["abrogato_da"], v["abrogato_da"])
            if a_v != v["abrogato_da"]:
                legge_di[a_v] = v["abrogato_da"]
            abr.setdefault(a_v, [v.get("data_abrogazione"), []])[1].append("vigenza_atto")
        if r_.get("abrogato_da_ricavato"):
            x_ = abr.setdefault(r_["abrogato_da_ricavato"], [r_.get("data_abrogazione_ricavata"), []])
            x_[0] = x_[0] or r_.get("data_abrogazione_ricavata")
            x_[1].append("ricavato")
            if r_.get("abrogante_conversione"):
                legge_di.setdefault(r_["abrogato_da_ricavato"], r_["abrogante_conversione"])
        for su in r_.get("abrogazioni_successive") or []:
            abr.setdefault(su["abrogato_da"], [su.get("dal"), []])[1].append("abrogazione_successiva")
            if su.get("abrogante_conversione"):
                legge_di.setdefault(su["abrogato_da"], su["abrogante_conversione"])
        for ab_, (d_, f_) in abr.items():
            if ab_ == aid:
                n["ABROGATO_DA_auto_abrogazione_tolta"] += 1
                continue
            if ab_ not in letti:
                stub.add(ab_)
            ab_c, reg_c, es_c = (
                TW.abrogante_effettivo(ab_, causanti, letti, per_num, cfg_w5)
                if con_part
                else (None, "", "non_applicabile")
            )
            omo_ = ab_ not in letti and TW.omonimo_letto(ab_, per_num)
            dub_, mot_dub = TW.abrogante_dubbio(omo_, ab_c, cfg_w5)
            rab.writerow(
                [
                    aid,
                    ab_,
                    "ABROGATO_DA",
                    d_ or "",
                    "avviso_abrogazione",
                    _arr(f_),
                    legge_di.get(ab_, ""),
                    ab_c or "",
                    reg_c if ab_c else "",
                    str(bool(ab_c)).lower(),
                    str(dub_).lower(),
                    mot_dub,
                ]
            )
            n["ABROGATO_DA_abrogante_dubbio"] += int(dub_)
            n["ABROGATO_DA"] += 1
            n["ABROGATO_DA_abrogante_corretto"] += int(bool(ab_c))
            if ab_ not in letti and TW.omonimo_letto(ab_, per_num):
                n["ABROGATO_DA_abrogante_non_letto_omonimo_letto"] += 1
                n[
                    "ABROGATO_DA_omonimo_"
                    + ("regio" if reg_c == cfg_w5["abrogante_regio"]["regola"] else (es_c if not ab_c else "href"))
                ] += 1
            if ab_c and ab_c not in letti:
                stub.add(ab_c)
            if dub_ or es_c == "senza_href":
                n["MODIFICA_ricavata_saltata_abrogante_ambiguo"] += 1
                continue
            coppie_mod[(ab_c or ab_, aid)] = "abrogazione"
            if ab_c and reg_c == cfg_w5["abrogante_omonimo"]["regola"]:
                coppie_href.add((ab_c, aid))
        for alid, A_ in (s.get("allegati_non_letti") or {}).items():
            nal.writerow(
                [
                    alid,
                    "Allegato",
                    aid,
                    A_.get("sezione") or "",
                    _arr(A_.get("attachment")),
                    A_.get("n_versioni") or 0,
                    A_.get("dal") or "",
                    A_.get("al") or "",
                    "false",
                    str(bool(A_.get("con_testo"))).lower(),
                    A_.get("motivo_senza_testo") or "",
                    A_.get("classe_testo") or "",
                    A_.get("tipo_testo") or "",
                    A_.get("n_parole") or 0,
                    "" if A_.get("versione_testo") is None else A_["versione_testo"],
                    A_.get("testo") or "",
                ]
            )
            n["Allegato"] += 1
            n["Allegato_con_testo"] += int(bool(A_.get("con_testo")))
            if A_.get("classe_testo") and not A_.get("con_testo"):
                n["Allegato_senza_testo|" + (A_.get("motivo_senza_testo") or "?")] += 1
            rha.writerow([aid, alid, "HA_ALLEGATO"])
            n["HA_ALLEGATO"] += 1
        for pid, P in s["partizioni"].items():
            npart.writerow([pid, "Partizione", aid, P["tipo"] or "", P["num"] or "", P["etichetta"] or ""])
            n["Partizione"] += 1
            rc.writerow([P["padre"] if P["padre"] in s["partizioni"] else aid, pid, "CONTIENE"])
            n["CONTIENE"] += 1
            prec = None
            for k_iv, iv in enumerate(P["intervalli"]):
                iid = "%s@%s#%d" % (pid, iv["dal"], k_iv)
                t = iv["testo"]
                testo = " ".join(str(x) for x in (t[1], " | ".join(" | ".join(r) for r in (t[2] or []))) if x)
                fl = list(iv["flag"] or [])
                if iv["dal"] and iv["dal"] < S.DATA_MINIMA and "data_fonte_non_plausibile" not in fl:
                    fl.append("data_fonte_non_plausibile")
                    n["Intervallo_data_fonte_non_plausibile"] += 1
                niv.writerow(
                    [
                        iid,
                        "Intervallo",
                        pid,
                        iv["dal"] or "",
                        iv["al"] or "",
                        iv["stato"],
                        _arr(fl),
                        t[0] or "",
                        testo,
                        iv["impronta"],
                        str("dopo_non_letto" in fl).lower(),
                        iv.get("motivo_fine") or "",
                        iv.get("dal_ricavato") or "",
                        iv.get("regola_dal_ricavato") or "",
                        str(bool(iv.get("anno_atto"))).lower(),
                        iv.get("anno_atto") or "",
                        iv.get("regola_anno_atto") or "",
                    ]
                )
                n["Intervallo"] += 1
                rhi.writerow([pid, iid, "HA_INTERVALLO"])
                n["HA_INTERVALLO"] += 1
                if prec:
                    rse.writerow([prec, iid, "SEGUE"])
                    n["SEGUE"] += 1
                prec = iid
        for k, e in enumerate(s["eventi"]):
            eid = "%s#ev%d" % (aid, k)
            an_ = TW.anno_atto_evento(e, aid, cfg_w5)
            nev.writerow(
                [
                    eid,
                    "Evento",
                    aid,
                    e["data"] or "",
                    str(bool(e["originale"])).lower(),
                    e.get("data_fonte") or "",
                    _arr(e.get("flag")),
                    "",
                    "",
                    str(bool(an_)).lower(),
                    an_ or "",
                    cfg_w5["data_fonte_non_plausibile"]["regola_evento"] if an_ else "",
                    TW.non_prima_del(data_di.get(aid), cfg_w5) if an_ else "",
                ]
            )
            n["Evento_anno_atto_ricavato"] += int(bool(an_))
            if e["atto"] and not e["originale"] and e["atto"] != aid:
                coppie_mod.setdefault((e["atto"], aid), "evento")
            n["Evento"] += 1
            rev.writerow([aid, eid, "EVENTO"])
            n["EVENTO"] += 1
            if e["atto"] and not e["originale"]:
                if e["atto"] not in letti:
                    stub.add(e["atto"])
                rca.writerow([eid, e["atto"], "CAUSATO_DA"])
                n["CAUSATO_DA"] += 1
        cambi_ = TW.cambi_per_data(s)
        for nv in s["novelle"]:
            if not nv["partizione"]:
                continue
            if (
                nv["partizione"] not in tutte_le_partizioni
                and nv["partizione"] not in letti
                and nv["partizione"] not in annessi
            ):
                n["NOVELLA_destinazione_assente"] += 1
                sd.writerow([aid, nv["partizione"], nv["dal"] or ""])
                continue
            for am in nv["atti_modificanti"] or [None]:
                src = am or aid
                if am and am not in letti:
                    stub.add(am)
                ric_, fin_ = TW.finestra_novella(nv["metodo_atti"], nv["dal"], cfg_w5)
                camb_ = TW.novella_cambia(nv["partizione"], nv["dal"], cambi_, s) if ric_ else True
                fl_ = TW.flag_novella(ric_, camb_, cfg_w5)
                riga_ = [
                    src,
                    nv["partizione"],
                    "NOVELLA",
                    nv["dal"] or "",
                    nv["tipo"]["textualMod"] or "",
                    nv["tipo"]["disposto"] or "",
                    nv["metodo_atti"] or "",
                    nv["testo"][:300],
                    str(ric_ or bool(fl_)).lower(),
                    fin_,
                    _arr(fl_),
                ]
                n["NOVELLA_senza_cambiamento"] += int(bool(fl_))
                n["NOVELLA_senza_cambiamento_" + (fin_ or "nessuna")] += int(bool(fl_))
                n["NOVELLA_cambiamento_non_determinabile"] += int(camb_ is None)
                n["NOVELLA_senza_cambiamento_%s" % ("annesso" if TW.e_annesso(nv["partizione"]) else "corpo")] += int(
                    bool(fl_)
                )
                rno.writerow(riga_)
                novelle_righe[tuple(riga_)] += 1
                n["NOVELLA"] += 1
                n["NOVELLA_finestra_" + (fin_ or "nessuna")] += 1
                n["NOVELLA_verso_allegato"] += int(nv["partizione"] in annessi)
        for m in s["modifiche_attive"]:
            if not m["atto_modificato"]:
                continue
            k = (aid, m["atto_modificato"])
            x = mod[k]
            x["n"] += 1
            x["tipi"].add(m["tipo"]["textualMod"] or "")
            if m["tipo"]["disposto"]:
                x["disposto"].add(m["tipo"]["disposto"])
            if len(x["fr"]) < 20:
                x["fr"].add(str(m["frammento_modificato"])[:60])
    for (da, a_), x in mod.items():
        if a_ not in letti:
            stub.add(a_)
        rmo.writerow(
            [da, a_, "MODIFICA", x["n"], _arr(sorted(x["tipi"])), _arr(sorted(x["disposto"])), _arr(sorted(x["fr"]))]
        )
        n["MODIFICA"] += 1
    for (b_, a__), mot_ in sorted(coppie_mod.items()):
        if b_ == a__ or (b_, a__) in mod:
            continue
        if b_ not in letti:
            stub.add(b_)
        da_href = (b_, a__) in coppie_href
        rmr.writerow(
            [
                b_,
                a__,
                "MODIFICA",
                "true",
                mot_,
                "modifica_ricavata_da_%s%s" % (mot_, "_abrogante_href" if da_href else ""),
            ]
        )
        n["MODIFICA_ricavata"] += 1
        n["MODIFICA_ricavata_" + mot_] += 1
        n["MODIFICA_ricavata_abrogante_da_href"] += int(da_href)
    n["NOVELLA_righe_identiche"] = sum(c_ - 1 for c_ in novelle_righe.values() if c_ > 1)
    primo_codice = {c: p[1].split("|")[0] for c, p in primo.items()}
    gruppi = CR.gruppi_da_duplicati(duplicati, primo_codice)
    occ, stati, assegnazioni = CR.risolvi_con_ripetuti(storici, gruppi, data_di)
    per_dest = collections.OrderedDict()
    ambigui = {}
    for o, d, liv, st, rif, forma, dal, al, ass, cand, *ext in occ:
        ori, mot, ot = (list(ext) + [None, None, None])[:3]
        if ass == "ambiguo":
            nid = "ambiguo:" + d
            ambigui.setdefault(nid, (d, set()))[1].update(cand)
            int_ = o.split("/")[0] == d.split("/")[0]
            rcam.writerow(
                [
                    o,
                    nid,
                    "CITA_AMBIGUA",
                    liv,
                    rif or "",
                    forma or "",
                    dal or "",
                    al or "",
                    _arr(cand),
                    ori or "",
                    mot or "",
                    ot or "",
                    str(int_).lower(),
                ]
            )
            n["CITA_AMBIGUA_interna"] += int(int_)
            n["CITA_AMBIGUA"] += 1
            per_dest[st] = per_dest.get(st, 0) + 1
            continue
        reg_d, causa, d_fonte, cand_t = "", "", "", ""
        x_ = d.split("/")[0]
        pz = x_.split("-")
        if x_ not in letti and x_ not in nel_catalogo and len(pz) == 3:
            cands_ = [y for y in per_an.get((pz[1], pz[2]), []) if y.split("-")[0] != pz[0]]
            if (
                len(cands_) == 1
                and CR.iso(data_di.get(cands_[0]))
                and CR.iso(data_di[cands_[0]]) in CR.date_scritte([forma])
            ):
                y_ = cands_[0]
                sotto_ = d.split("/", 1)[1] if "/" in d else (rif if liv != "atto" else "")
                d_fonte, reg_d = (d if "/" in d or not rif else "%s/%s" % (d, rif)), "tipo_da_catalogo_data_scritta"
                if not sotto_:
                    d = y_
                elif "%s/%s" % (y_, sotto_) in tutte_le_partizioni:
                    d, st, rif = "%s/%s" % (y_, sotto_), "risolta", None
                else:
                    d, st, rif = y_, "non_risolta", sotto_
                x_ = y_
            elif len(cands_) == 1:
                cand_t = cands_[0]
        if st == "non_risolta" and rif and x_ in letti:
            trovate = in_contenitore(x_, rif)
            if len(trovate) == 1:
                d, st, rif, reg_d = (
                    trovate[0],
                    "risolta",
                    None,
                    (reg_d + "+" if reg_d else "") + "partizione_in_contenitore",
                )
            elif trovate:
                causa = "piu_contenitori"
            elif not part_di.get(x_):
                causa = "atto_senza_partizioni"
            elif "%s/%s" % (x_, rif.split("/")[0]) in tutte_le_partizioni:
                causa = "sotto_partizione_assente"
            else:
                causa = "partizione_assente"
        if x_ not in letti:
            causa = "atto_non_letto"
            stub.add(x_)
        cat_ = "" if x_ in letti else str(x_ in nel_catalogo).lower()
        rci.writerow(
            [
                o,
                d,
                "CITA",
                liv,
                st,
                rif or "",
                forma or "",
                dal or "",
                al or "",
                ass,
                _arr(cand),
                ori or "",
                mot or "",
                ot or "",
                reg_d,
                causa,
                cat_,
                str(o.split("/")[0] == x_).lower(),
                d_fonte,
                cand_t,
            ]
        )
        n["CITA_tipo_da_catalogo_data_scritta"] += int(bool(d_fonte))
        n["CITA_candidato_tipo_diverso_senza_prova"] += int(bool(cand_t))
        n["CITA_interna"] += int(o.split("/")[0] == x_)
        n["CITA_regola_partizione_in_contenitore"] += int("partizione_in_contenitore" in reg_d)
        if causa:
            n["CITA_causa_" + causa] += 1
        n["CITA"] += 1
        n["CITA_da_allegato"] += int(o in annessi)
        per_dest[st] = per_dest.get(st, 0) + 1
    for nid, (d, cand) in ambigui.items():
        namb.writerow([nid, "Ambiguo", d, _arr(sorted(cand))])
        n["Ambiguo"] += 1
    for x in sorted(stub - letti):
        na.writerow(
            [x, "Atto", "", "", "", "", 0, "false", "false", "", x, "false"]
            + _ricavata(None)
            + ["non_letto"]
            + ["", "", ""]
            + ["", ""]
            + ["false", "", "", "", "", "", "", ""]
        )
        n["Atto"] += 1
        n["Atto_non_letto"] += 1
    for f, _ in W.values():
        f.close()
    n.update({"ANNESSI_" + k_: v_ for k_, v_ in cont_ann.items()})
    n.update({"WP5_" + k_: v_ for k_, v_ in sorted(cont_w5.items())})
    for k_ in (
        "MODIFICA_ricavata",
        "MODIFICA_ricavata_abrogazione",
        "MODIFICA_ricavata_evento",
        "ABROGATO_DA_auto_abrogazione_tolta",
        "ABROGATO_DA_abrogante_corretto",
        "Evento_anno_atto_ricavato",
        "Atto_stato_ricavato_abrogato",
        "Atto_stato_ricavato_abrogato_fonte",
        "Atto_data_conferma_abrogazione",
        "ABROGATO_DA_abrogante_non_letto_omonimo_letto",
        "ABROGATO_DA_omonimo_regio",
        "ABROGATO_DA_omonimo_href",
        "ABROGATO_DA_omonimo_senza_href",
        "ABROGATO_DA_abrogante_dubbio",
        "MODIFICA_ricavata_saltata_abrogante_ambiguo",
        "MODIFICA_ricavata_abrogante_da_href",
        "NOVELLA_senza_cambiamento",
        "NOVELLA_senza_cambiamento_entro_15_giorni",
        "NOVELLA_senza_cambiamento_oltre_15_giorni",
        "NOVELLA_cambiamento_non_determinabile",
        "NOVELLA_senza_cambiamento_annesso",
        "NOVELLA_senza_cambiamento_corpo",
    ):
        n[k_] += 0
    man = {
        "csv": {},
        "conteggi": dict(n),
        "citazioni_per_stato": dict(stati),
        "atti_letti": len(letti),
        "atti_non_letti": len(stub - letti),
        "duplicati_scartati": [],
        "disambiguati": len(duplicati),
        "disambiguati_per_classe": dict(collections.Counter(d["classe"] for d in duplicati)),
        "citazioni_per_assegnazione": dict(assegnazioni),
        "id_canonici_ripetuti": len(gruppi),
    }
    with open("%s/../DISAMBIGUATI.tsv" % a.out, "w", encoding="utf-8") as f:
        cols = [
            "chiave",
            "id_canonico",
            "id",
            "codice",
            "primo",
            "data_atto",
            "gu",
            "data_atto_primo",
            "gu_primo",
            "classe",
        ]
        f.write("\t".join(cols) + "\n")
        for d in duplicati:
            f.write("\t".join(str(d[c] or "") for c in cols) + "\n")
    for p in sorted(glob.glob(a.out + "/*.csv")):
        man["csv"][os.path.basename(p)] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    json.dump(man, open(a.out + "/MANIFEST.json", "w"), indent=1)
    print(json.dumps(man["conteggi"]), json.dumps(man["citazioni_per_stato"]))


def previsti_dal_manifest(man):
    att = dict(man)
    att["MODIFICA"] = man.get("MODIFICA", 0) + man.get("MODIFICA_ricavata", 0)
    return att


def verifica(a):
    from neo4j import GraphDatabase

    man = json.load(open(a.manifest))["conteggi"]
    drv = GraphDatabase.driver("bolt://127.0.0.1:%d" % a.porta, auth=("neo4j", os.environ["NEO4J_PASSWORD"]))
    out = {"etichette": {}, "tipi": {}, "interrogazioni": {}}
    with drv.session() as s:
        for et in ("Atto", "Partizione", "Intervallo", "Evento", "Ambiguo", "Allegato"):
            out["etichette"][et] = s.run("MATCH (n:%s) RETURN count(n) AS c" % et).single()["c"]
        for t in (
            "CONTIENE",
            "HA_INTERVALLO",
            "SEGUE",
            "EVENTO",
            "CAUSATO_DA",
            "NOVELLA",
            "MODIFICA",
            "CITA",
            "CITA_AMBIGUA",
            "ABROGATO_DA",
            "HA_ALLEGATO",
        ):
            out["tipi"][t] = s.run("MATCH ()-[r:%s]->() RETURN count(r) AS c" % t).single()["c"]
        q = {
            "81_partizioni": "MATCH (:Atto {id:'dlgs-2008-81'})-[:CONTIENE*]->(p:Partizione) RETURN count(DISTINCT p) AS c",
            "81_intervalli": "MATCH (:Atto {id:'dlgs-2008-81'})-[:CONTIENE*]->(:Partizione)-[:HA_INTERVALLO]->(i) RETURN count(i) "
            "AS c",
            "atti_che_citano_81": "MATCH (p:Partizione)-[:CITA]->(d) WHERE d.id = 'dlgs-2008-81' OR d.id STARTS WITH 'dlgs-2008-81/' "
            "MATCH (a:Atto)-[:CONTIENE*]->(p) WHERE a.id <> 'dlgs-2008-81' RETURN count(DISTINCT a) AS c",
            "atti_che_modificano_81": "MATCH (a:Atto)-[:MODIFICA]->(:Atto {id:'dlgs-2008-81'}) RETURN count(DISTINCT a) AS c",
            "novelle_sull_81": "MATCH ()-[r:NOVELLA]->(p:Partizione {atto:'dlgs-2008-81'}) RETURN count(r) AS c",
            "art2_81_intervalli": "MATCH (:Partizione {id:'dlgs-2008-81/art-2'})-[:HA_INTERVALLO]->(i) RETURN i.dal AS dal, i.al "
            "AS al, i.stato AS stato ORDER BY i.dal",
            "vigenti_81_al_2015_01_01": "MATCH (:Atto {id:'dlgs-2008-81'})-[:CONTIENE*]->(:Partizione)-[:HA_INTERVALLO]->(i) "
            "WHERE i.dal <= date('2015-01-01') AND (i.al IS NULL OR i.al >= date('2015-01-01')) AND i.stato='vigente' "
            "RETURN count(i) AS c",
        }
        q["cita_verso_81"] = (
            "MATCH (p)-[:CITA]->(d) WHERE d.id = 'dlgs-2008-81' OR d.id STARTS WITH 'dlgs-2008-81/' RETURN "
            "count(*) AS c"
        )
        q["atto_81"] = (
            "MATCH (a:Atto {id:'dlgs-2008-81'}) RETURN a.letto AS letto, a.n_versioni AS n_versioni, a.codice AS codice"
        )
        q["atti_disambiguati"] = "MATCH (a:Atto) WHERE a.disambiguato RETURN count(a) AS c"
        q["partizioni_di_atti_disambiguati"] = "MATCH (p:Partizione) WHERE p.atto CONTAINS '~' RETURN count(p) AS c"
        q["esempio_rd_1861_408"] = (
            "MATCH (a:Atto) WHERE a.id_canonico = 'rd-1861-408' RETURN a.id AS id, a.codice AS codice, a.n_versioni "
            "AS v ORDER BY id"
        )
        for k, c in q.items():
            t0 = time.time()
            r = [dict(x) for x in s.run(c)]
            out["interrogazioni"][k] = {
                "risultato": [{kk: str(vv) for kk, vv in x.items()} for x in r][:20],
                "secondi": round(time.time() - t0, 3),
            }
    drv.close()
    att = previsti_dal_manifest(man)
    diff = {
        k: (out["etichette"].get(k, out["tipi"].get(k)), att.get(k))
        for k in list(out["etichette"]) + list(out["tipi"])
        if out["etichette"].get(k, out["tipi"].get(k)) != att.get(k, 0)
    }
    out["diverse_dal_manifest"] = diff
    out["ok"] = not diff
    json.dump(out, open(a.out, "w"), indent=1, ensure_ascii=False)
    print("verify", "passed" if not diff else "failed %s" % diff)


def main(argv=None):
    ap = argparse.ArgumentParser()
    s = ap.add_subparsers(dest="cmd", required=True)
    p = s.add_parser("esporta")
    p.add_argument("--storici", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--src", default="")
    p.add_argument("--campione", default="")
    p.add_argument(
        "--eiv", default="", help="N2: tabella id<TAB>entrata in vigore (annessi_data eiv); di base dagli storici dati"
    )
    p.add_argument(
        "--k-dichiarati",
        dest="k_dichiarati",
        default="",
        help="TSV (atto, causa) degli atti senza partizioni dichiarati: il controllo K non li conta",
    )
    p = s.add_parser("verifica")
    p.add_argument("--porta", type=int, required=True)
    p.add_argument("--manifest", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    {"esporta": esporta, "verifica": verifica}[a.cmd](a)


if __name__ == "__main__":
    main()
