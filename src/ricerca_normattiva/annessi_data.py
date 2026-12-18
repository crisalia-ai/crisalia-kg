"""Repeal date of annexed-text articles made only of a heading and a repeal placeholder."""

import argparse
import collections
import glob
import gzip
import json
import os
from datetime import date, timedelta

from ricerca_normattiva import config_allegati as CFG

FLAG = "abrogato_annesso"


def _g(s):
    return date.fromisoformat(s)


def giorno_prima(s):
    return (_g(s) - timedelta(days=1)).isoformat()


def eiv_di(s):
    if not s.get("partizioni"):
        return None
    v = s.get("versioni") or []
    if v and v[0].get("V") == 0 and v[0].get("dal"):
        return v[0]["dal"]
    return None


def eiv_da_storici(storici):
    out = {}
    for s in storici:
        e = eiv_di(s)
        if e and s["atto"] not in out:
            out[s["atto"]] = e
    return out


def scrivi_eiv(eiv, path):
    with open(path, "w", encoding="utf-8") as f:
        for k in sorted(eiv):
            f.write("%s\t%s\n" % (k, eiv[k]))


def leggi_eiv(path):
    out = {}
    for riga in open(path, encoding="utf-8"):
        k, _, v = riga.rstrip("\n").partition("\t")
        if k:
            out[k] = v
    return out


def corsa_finale(ivs):
    if not ivs or ivs[-1]["stato"] != "abrogato" or ivs[-1]["al"] is not None:
        return None
    k = len(ivs) - 1
    while k > 0 and ivs[k - 1]["stato"] == "abrogato":
        k -= 1
    return k


def _con_flag(iv, *nuovi):
    iv["flag"] = list(iv["flag"]) + [f for f in nuovi if f not in iv["flag"]]


def sposta(ivs, k, nuova):
    iv = ivs[k]
    if nuova == iv["dal"]:
        return "uguale"
    prec = ivs[k - 1] if k > 0 else None
    if prec is None and nuova < iv["dal"]:
        return "prima_dell_inizio"
    if prec is not None and nuova <= prec["dal"]:
        return "prima_dell_intervallo_precedente"
    if iv["al"] is not None and nuova > iv["al"]:
        return "dopo_la_fine"
    if prec is not None:
        prec["al"] = giorno_prima(nuova)
    iv["dal"] = nuova
    return "spostata"


def _giorni(a, b):
    return (_g(a) - _g(b)).days


def data_dell_abrogazione(d_v, eiv_ab, come_modificato, soglia):
    if eiv_ab is None:
        return d_v, "data_da_versione", ""
    if eiv_ab >= d_v:
        return eiv_ab, "entrata_in_vigore_abrogante", ""
    if come_modificato:
        return d_v, "efficacia_differita", "come_modificato"
    if _giorni(d_v, eiv_ab) >= soglia:
        return eiv_ab, "entrata_in_vigore_abrogante", "versione_tardiva"
    return d_v, "efficacia_differita", ""


def risolvi_date_annessi(storici, eiv, cfg=None):
    cfg = cfg or CFG.carica()
    soglia = cfg["date_annessi"]["soglia_versione_tardiva_giorni"]
    regola_d5 = bool(cfg["date_annessi"]["regola_d5"])
    cont = collections.Counter()
    righe = []
    for s in storici:
        lista = s.get("annessi_abrogati")
        if not lista:
            continue
        part = s["partizioni"]
        det_tutti = s.get("annessi_dettaglio") or {}
        oss = s.get("osservato_fino_al")
        disc = None
        for pid in lista:
            ivs = part[pid]["intervalli"]
            k = corsa_finale(ivs)
            riga = {
                "atto": s["atto"],
                "partizione": pid,
                "abrogante": None,
                "dal_prima": None,
                "dal_dopo": None,
                "fonte_data": None,
                "flag": "",
                "futuro": 0,
                "esito": None,
                "figli_spostati": 0,
                "figli_non_spostati": 0,
            }
            righe.append(riga)
            if k is None or FLAG not in ivs[k]["flag"]:
                riga["esito"] = "fuori_dalla_corsa_finale"
                cont["fuori_dalla_corsa_finale"] += 1
                continue
            iv = ivs[k]
            det = det_tutti.get(pid)
            if det:
                ab = det.get("abrogato_da")
                d_v = det.get("dal") or iv["dal"]
                romana, comemod = bool(det.get("serie_romana")), bool(det.get("come_modificato"))
                if not ab and not romana and not det.get("da_segnaposto"):
                    ab = (iv.get("vigenza_parser") or {}).get("abrogato_da")
            else:
                ab = (iv.get("vigenza_parser") or {}).get("abrogato_da")
                d_v, romana, comemod = iv["dal"], False, False
            riga.update(abrogante=ab, dal_prima=iv["dal"])
            if regola_d5:
                nuova, fonte, flag = data_dell_abrogazione(d_v, eiv.get(ab) if ab else None, comemod, soglia)
            else:
                nuova, fonte, flag = iv["dal"], "data_da_versione", ""
            vecchia = iv["dal"]
            esito = sposta(ivs, k, nuova)
            riga["esito"] = esito
            nuovi_flag = []
            incoerente = esito not in ("uguale", "spostata")
            if incoerente:
                nuova, fonte, flag = iv["dal"], "data_da_versione", ""
                nuovi_flag += ["data_da_versione", "data_abrogante_incoerente"]
                cont["data_abrogante_incoerente:" + esito] += 1
            elif fonte == "entrata_in_vigore_abrogante":
                nuovi_flag.append("data_da_abrogante")
            elif fonte == "efficacia_differita":
                nuovi_flag.append("efficacia_differita")
            else:
                nuovi_flag.append("data_da_versione")
                riga["esito"] = (
                    "d5_spenta"
                    if not regola_d5
                    else "abrogante_serie_romana"
                    if romana
                    else ("abrogante_non_riconoscibile" if not ab else "abrogante_senza_entrata_in_vigore")
                )
            romana = romana and regola_d5
            if romana:
                nuovi_flag.append("abrogante_serie_romana")
            if flag:
                nuovi_flag.append(flag)
            if flag or romana:
                nuovi_flag.append("data_incerta")
            if oss and nuova > oss:
                nuovi_flag.append("futuro")
                riga["futuro"] = 1
                cont["futuro"] += 1
            _con_flag(iv, *nuovi_flag)
            riga.update(dal_dopo=iv["dal"], fonte_data="versione" if fonte == "data_da_versione" else fonte, flag=flag)
            cont["fonte:" + riga["fonte_data"]] += 1
            if flag:
                cont["flag:" + flag] += 1
            if romana:
                cont["serie_romana"] += 1
            if incoerente:
                continue
            cont["data_" + esito] += 1
            if esito == "spostata":
                if disc is None:
                    disc = collections.defaultdict(list)
                    for q in part:
                        seg = q.split("/")
                        if len(seg) > 3:
                            disc["/".join(seg[:3])].append(q)
                for q in disc.get(pid, ()):
                    ivq = part[q]["intervalli"]
                    kq = corsa_finale(ivq)
                    if kq is None:
                        continue
                    x = ivq[kq]
                    vp = x.get("vigenza_parser") or {}
                    if vp.get("ereditata_da") != pid or x["dal"] != vecchia:
                        continue
                    if sposta(ivq, kq, nuova) == "spostata":
                        _con_flag(x, *nuovi_flag)
                        riga["figli_spostati"] += 1
                    else:
                        riga["figli_non_spostati"] += 1
                cont["figli_spostati"] += riga["figli_spostati"]
                cont["figli_non_spostati"] += riga["figli_non_spostati"]
    return cont, righe


def carica(dir_):
    for f in sorted(glob.glob(dir_ + "/*.json.gz")):
        with gzip.open(f, "rt", encoding="utf-8") as g:
            yield json.load(g)


def cmd_eiv(a):
    eiv = eiv_da_storici(carica(a.storici))
    scrivi_eiv(eiv, a.out)
    print("atti con entrata in vigore:", len(eiv))


def main(argv=None):
    ap = argparse.ArgumentParser()
    s = ap.add_subparsers(dest="cmd", required=True)
    p = s.add_parser("eiv")
    p.add_argument("--storici", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    {"eiv": cmd_eiv}[a.cmd](a)


if __name__ == "__main__":
    main()
