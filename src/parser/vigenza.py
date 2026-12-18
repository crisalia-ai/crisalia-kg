"""Validity of every partition, from the placeholders of repealed or suppressed parts in the multi-version text."""

from __future__ import annotations

import argparse
import copy
import json
import logging
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET

from parser.config import carica
from parser.normattiva import DatoMancante, Fonte, giorno_prima, registro
from parser.struttura import chiave_o_testo, nel_file, registra_altra_fonte, registra_scarto, registri_vuoti

log = logging.getLogger("parser.vigenza")

NS = "{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}"
FOGLIE = ("articolo", "comma", "lettera", "numero", "paragrafo", "allegato")
CONTENITORI = ("libro", "parte", "titolo", "capo", "sezione")


def _rx(chiave):
    return re.compile(carica()["abrogazione"][chiave])


def _senza_etichetta(t: str) -> str:
    from parser import struttura

    a = struttura.articolo(t) if t.strip() else None
    t = a[2] if a else t
    t = re.sub(r"^\s*allegato\s+(?!(?:abrogat|soppress))[\w-]+(?:\s+(?:bis|ter))?\.?\s*", "", t, flags=re.I)
    t2 = re.sub(carica()["abrogazione"]["intestazione_prima_del_segnaposto"], "", t, count=1)
    if t2 != t:
        return t2
    m = re.match(r"^\s*([^()]{1,80}?)\s*" + carica()["abrogazione"]["segnaposto_dopo_intestazione"], t)
    if m:
        from parser.lettori.akn import forma_ricerca

        if forma_ricerca(m.group(1)):
            return t[m.end() :]
    return t


def _testi(nodo):
    out = []

    def rec(n):
        if n.get("testo"):
            out.append(n["testo"])
        for r in n.get("celle") or []:
            out.extend(c for c in r if c.strip())
        for f in n.get("figli") or []:
            rec(f)

    rec(nodo)
    return out


def intero(nodo) -> bool:
    if nodo["tipo"] not in FOGLIE:
        return False
    rx = _rx("segnaposto_partizione")
    testi = [_senza_etichetta(t).strip() for t in _testi(nodo)]
    testi = [t for t in testi if t]
    if bool(testi) and all(rx.fullmatch(t) for t in testi):
        return True
    return _segnaposto_su_piu_righe(nodo, testi, rx)


def _segnaposto_su_piu_righe(nodo, testi, rx) -> bool:
    if nodo["tipo"] != "allegato" or not 2 <= len(testi) <= 3 or not rx.fullmatch(testi[0]):
        return False
    figli = nodo.get("figli") or []
    if not figli or any(f["tipo"] != "paragrafo" or f.get("figli") or f.get("celle") for f in figli):
        return False
    t0 = testi[0].rstrip()
    aperta = t0.count("((") > t0.count("))")
    if t0.endswith("))") or not (aperta or t0.endswith(",")):
        return False
    if not re.match(
        r"(?:CONVERTIT|COME\s+MODIFICAT|MODIFICAT|E\s+DAL|NONCHE|CON\s|DAL\s|DALLA\s|DALL['’])", testi[1].lstrip("( ")
    ):
        return False
    if any(re.search(r"[a-zàèéìòù]", t) for t in testi[1:]):
        return False
    if aperta:
        tutto = " ".join(testi)
        if tutto.count("((") != tutto.count("))") or not testi[-1].rstrip().rstrip(".;").endswith("))"):
            return False
    return True


def trova(nodi) -> list[dict]:
    rx_cont, rx_fr = _rx("contenitore"), _rx("frammento")
    out = []

    def rec(n):
        if intero(n):
            out.append({"id": n["id"], "tipo": "partizione"})
            return
        if n["tipo"] in CONTENITORI and n.get("rubrica") and rx_cont.search(n["rubrica"]):
            out.append({"id": n["id"], "tipo": "contenitore"})
        for campo in ("testo", "rubrica"):
            for m in rx_fr.finditer(n.get(campo) or ""):
                out.append({"id": n["id"], "tipo": "frammento", "campo": campo, "frammento": m.group(0).strip()})
        for r in n.get("celle") or []:
            for c in r:
                for m in rx_fr.finditer(c):
                    out.append({"id": n["id"], "tipo": "frammento", "campo": "celle", "frammento": m.group(0).strip()})
        for f in n.get("figli") or []:
            rec(f)

    for n in nodi:
        rec(n)
    return out


def chiave(voce) -> str:
    return voce["id"] + ("#" + voce["frammento"] if voce["tipo"] == "frammento" else "")


def _indice(doc) -> dict:
    from parser.schema import itera

    return {n["id"]: n for n, _, _ in itera(doc)}


def stato(nodo, voce) -> str:
    if nodo is None:
        return "assente"
    if voce["tipo"] == "partizione":
        if intero(nodo):
            return "segnaposto"
        return "testo" if _testi(nodo) or nodo.get("rubrica") else "assente"
    if voce["tipo"] == "contenitore":
        return "segnaposto" if nodo.get("rubrica") and _rx("contenitore").search(nodo["rubrica"]) else "testo"
    presente = (
        voce["frammento"] in (nodo.get("testo") or "")
        or voce["frammento"] in (nodo.get("rubrica") or "")
        or any(voce["frammento"] in c for r in nodo.get("celle") or [] for c in r)
    )
    return "segnaposto" if presente else "testo"


def _pota_spostati(interno: dict, pid: str, nuovo: dict, tutti: bool = False):
    if "spostato" not in interno:
        return
    restano = set() if tutti else {chiave_o_testo(x) for x in _testi_sottoalbero(nuovo)}
    interno["spostato"] = [
        s
        for s in interno["spostato"]
        if not ((s["dove"] == pid or s["dove"].startswith(pid + "/")) and chiave_o_testo(s["testo"]) not in restano)
    ]


def _testi_usciti(prima, dopo) -> list[str]:
    resta = {}
    for t in _testi_sottoalbero(dopo):
        resta[t] = resta.get(t, 0) + 1
    out = []
    for t in _testi_sottoalbero(prima):
        if resta.get(t):
            resta[t] -= 1
        else:
            out.append(t)
    return out


def _testi_ed_etichette(nodo) -> list[str]:
    out = [nodo.get(k) for k in ("etichetta", "rubrica", "testo") if nodo.get(k)]
    out += [c for r in nodo.get("celle") or [] for c in r]
    for f in nodo["figli"]:
        out += _testi_ed_etichette(f)
    return out


PROV_CONTENITORE_RICERCA = {"nome": "profilo ricerca: attachment per articolo"}


def _voci_per_articolo(interno: dict, atto_id: str, nodo: dict, prov: dict, reg: dict, file) -> None:
    figli = [f["id"] for f in nodo["figli"]]
    pieno = lambda k: k if k.startswith(atto_id + "/") else "%s/%s" % (atto_id, k)

    def a_chi(k):
        k = pieno(k)
        return next((f for f in figli if k == f or k.startswith(f + "/")), figli[0])

    regs = {f: registri_vuoti() for f in figli}
    for chiave in ("testo_fonte", "apparato"):
        for k, v in reg[chiave].items():
            regs[a_chi(k)][chiave][k] = v
    for chiave in ("scartato", "spostato"):
        for x in reg[chiave]:
            regs[a_chi(x["dove"])][chiave].append(x)
    for f in figli:
        registra_altra_fonte(interno, atto_id, [f], file, nel_file(prov[f]), "versione_giorno_prima", regs[f])


def _pezzi_per_articolo(nodo: dict, nid: str) -> list:
    out = [(nid, x) for x in (nodo.get(k) for k in ("etichetta", "rubrica", "testo")) if x]
    for f in nodo["figli"]:
        out += [(f.get("id") or nid, x) for x in _testi_ed_etichette(f)]
    return out


def _punto_condiviso(prov: dict, nid: str, punto: dict) -> bool:
    k, v = next(iter(punto.items()))
    return any(x != nid and not x.startswith(nid + "/") and p.get(k) == v for x, p in prov.items())


def _prima_riga(nodo: dict, testo_fonte: dict) -> str:
    tf = testo_fonte.get(nodo["id"], {})
    t = tf.get("testo") or nodo.get("testo") or tf.get("rubrica") or nodo.get("rubrica") or ""
    return " ".join(x for x in (nodo.get("etichetta"), t[:80]) if x)


def _testi_sottoalbero(nodo) -> list[str]:
    out = [nodo.get(k) for k in ("testo", "rubrica") if nodo.get(k)]
    out += [c for r in nodo.get("celle") or [] for c in r]
    for f in nodo["figli"]:
        out += _testi_sottoalbero(f)
    return out


def abrogato_da(testo: str) -> str | None:
    from parser.lettori.akn import _abrogato_da

    return _abrogato_da(testo)


def _testo_segnaposto(nodo, voce) -> str:
    if voce["tipo"] == "partizione":
        return " ".join(_testi(nodo))
    if voce["tipo"] == "contenitore":
        return nodo.get("rubrica") or ""
    return voce["frammento"]


class Risalita:
    def __init__(self, atto_id: str, fonte: Fonte):
        from parser.lettori import atto_da_registro

        self.atto = atto_da_registro(atto_id)
        self.fonte = fonte
        self.voce = fonte.risolvi(self.atto)
        self._docs = {}
        xml, self.corrente = fonte.akn(atto_id)
        root = ET.fromstring(xml)
        date_ = {e.get("date").replace("-", "") for e in root.iter(NS + "eventRef") if e.get("date")}
        self.eventi = sorted(date_ | {self.voce["data_gu"].replace("-", "")})

    def doc(self, vigenza: str):
        if vigenza not in self._docs:
            from parser.lettori.akn import LettoreAKN

            try:
                d = LettoreAKN(self.atto, self.fonte, vigenza=vigenza, grezzo=True).leggi()
                self._docs[vigenza] = (d, _indice(d), d["sorgente"]["data_espressione"])
            except RuntimeError as e:
                if isinstance(e, DatoMancante):
                    raise
                self._docs[vigenza] = None
        return self._docs[vigenza]

    def _stato(self, vigenza, voce):
        x = self.doc(vigenza)
        if x is None:
            return "assente"
        if voce["tipo"] == "frammento" and re.search(r"/nov-\d+$", voce["id"]):
            padre = x[1].get(re.sub(r"/nov-\d+$", "", voce["id"]))
            if padre is None:
                return "assente"
            presente = any(voce["frammento"] in t for t in _testi_sottoalbero(padre))
            return "segnaposto" if presente else "testo"
        nodo = x[1].get(voce["id"])
        s = stato(nodo, voce)
        if (
            s == "assente"
            and nodo is not None
            and voce["id"] in (x[0]["_interno"].get("contenuto_non_riprodotto") or [])
        ):
            return "testo"
        return s

    def data(self, voce: dict, fino_a: str) -> dict:
        cand = sorted({e for e in self.eventi if e <= fino_a} | {fino_a})
        if self._stato(fino_a, voce) != "segnaposto":
            return {"esito": "segnaposto assente alla data di partenza %s" % fino_a}
        lo, hi = -1, len(cand) - 1
        while hi - lo > 1:
            m = (lo + hi) // 2
            if self._stato(cand[m], voce) == "segnaposto":
                hi = m
            else:
                lo = m
        from datetime import datetime, timedelta

        g = lambda s: datetime.strptime(s, "%Y%m%d").date()
        a = g(cand[lo]) if lo >= 0 else g(cand[hi]) - timedelta(days=1)
        b = g(cand[hi])
        while (b - a).days > 1:
            m = a + (b - a) / 2
            if self._stato(m.strftime("%Y%m%d"), voce) == "segnaposto":
                b = m
            else:
                a = m
        d = b.strftime("%Y%m%d")
        prec = giorno_prima(d)
        s_prec = self._stato(prec, voce)
        s_d = self._stato(d, voce)
        esito = {"data": d, "vigenza_prec": prec, "stato_prec": s_prec, "stato_d": s_d, "sonde": len(cand)}
        if s_d == "segnaposto" and s_prec == "assente" and voce["tipo"] == "frammento":
            x_d = self.doc(d)
            esito.update(
                esito="ok",
                nota="a D-1 la partizione non c'è: data della prima versione con la dicitura",
                abrogato_da=abrogato_da(voce["frammento"]),
                espressione_d=x_d[2],
            )
            return esito
        if s_d == "segnaposto" and s_prec == "assente":
            t = next((c for c in reversed([c for c in cand if c < d]) if self._stato(c, voce) == "testo"), None)
            if t is not None:
                a2, b2 = g(t), g(d)
                while (b2 - a2).days > 1:
                    m = a2 + (b2 - a2) / 2
                    if self._stato(m.strftime("%Y%m%d"), voce) == "testo":
                        a2 = m
                    else:
                        b2 = m
                d_seg = d
                d = b2.strftime("%Y%m%d")
                prec = giorno_prima(d)
                s_prec, s_d = self._stato(prec, voce), self._stato(d, voce)
                esito.update(
                    data=d,
                    vigenza_prec=prec,
                    stato_prec=s_prec,
                    stato_d=s_d,
                    nota="partizione assente dal %s; segnaposto dal %s" % (d, d_seg),
                )
                if s_prec == "testo":
                    x_seg, x_prec = self.doc(d_seg), self.doc(prec)
                    esito["espressione_prec"] = x_prec[2]
                    esito["abrogato_da"] = abrogato_da(_testo_segnaposto(x_seg[1][voce["id"]], voce))
                    esito["esito"] = "ok"
                    return esito
        if s_d != "segnaposto" or s_prec != "testo":
            esito["esito"] = "verifica fallita: a D %s, a D-1 %s" % (s_d, s_prec)
            return esito
        x_d, x_prec = self.doc(d), self.doc(prec)
        esito["espressione_prec"] = x_prec[2]
        esito["espressione_d"] = x_d[2]
        esito["abrogato_da"] = abrogato_da(_testo_segnaposto(x_d[1][voce["id"]], voce))
        esito["esito"] = "ok"
        return esito


def risali(atto_id: str, fonte: Fonte) -> dict:
    r = Risalita(atto_id, fonte)
    d, _, _ = r.doc(r.corrente)
    da_fare = [(v, r.corrente) for v in trova(d["partizioni"] + d["allegati"])]
    out = {}
    while da_fare:
        voce, fino_a = da_fare.pop(0)
        k = chiave(voce)
        if k in out:
            continue
        esito = r.data(voce, fino_a)
        out[k] = dict(voce, fino_a=fino_a, **esito)
        log.info("%s %s: %s %s", atto_id, k[:90], esito.get("esito"), esito.get("data"))
        if esito.get("esito") == "ok" and voce["tipo"] == "partizione":
            nodo = r.doc(esito["vigenza_prec"])[1][voce["id"]]
            da_fare += [(v, esito["vigenza_prec"]) for v in trova([nodo])]
    from parser import controlli
    from parser.struttura import per_completezza

    compl = {}
    for v in sorted({e["vigenza_prec"] for e in out.values() if e.get("esito") == "ok"}):
        dp = r.doc(v)[0]
        c = controlli.completezza(dp["_interno"]["testo_sorgente"], per_completezza(dp))
        compl[v] = {
            "ok": c.ok,
            "mancanti": sum(c.dettagli["mancanti"].values()),
            "eccesso": sum(c.dettagli["eccesso"].values()),
        }
    return {
        "atto": atto_id,
        "corrente": r.corrente,
        "eventi": len(r.eventi),
        "voci": out,
        "completezza_versioni_prec": compl,
    }


def _file(fonte: Fonte, atto_id: str):
    return fonte.cartella / ("%s_d1.json" % fonte.indice[atto_id]["codice"])


def risali_tutti(ids=None):
    fonte = Fonte(rete=True)
    for i, atto in registro().items():
        if atto["sorgente"] != "akn" or (ids and i not in ids):
            continue
        ris = risali(i, fonte)
        _file(fonte, i).write_text(json.dumps(ris, ensure_ascii=False, indent=1), encoding="utf-8")
        esiti = [v.get("esito") for v in ris["voci"].values()]
        log.info(
            "%s: %d voci, %d ok; versioni del giorno prima complete %d/%d",
            i,
            len(esiti),
            esiti.count("ok"),
            sum(x["ok"] for x in ris["completezza_versioni_prec"].values()),
            len(ris["completezza_versioni_prec"]),
        )


def _padre_e_indice(doc, pid):
    def rec(lista):
        for i, n in enumerate(lista):
            if n["id"] == pid:
                return lista, i
            r = rec(n.get("figli") or [])
            if r:
                return r
        return None

    return rec(doc["partizioni"]) or rec(doc["allegati"])


def _iso(aaaammgg):
    return "%s-%s-%s" % (aaaammgg[:4], aaaammgg[4:6], aaaammgg[6:]) if aaaammgg else None


def _senza_etichette_nude(testo: str) -> tuple[str, list]:
    out, tolte = [], []
    for r in testo.split("\n"):
        m = re.fullmatch(r"\s*([a-z0-9]{1,4}(?:-[a-z]+)?\))\s*([\"”»]?[.;,]*)\s*", r)
        if m and out:
            out[-1] = out[-1].rstrip() + m.group(2)
            tolte.append(m.group(1))
            continue
        out.append(r)
    return "\n".join(out), tolte


def _togli_frammento(testo: str, frammento: str) -> str:
    if testo is None:
        return None
    t = testo.replace(frammento, "\x00")
    punto = r"\.(?!\s?\.)"
    t = re.sub(r"([.;:])\s*\x00\s*(?:;|%s)+" % punto, r"\1", t)
    t = re.sub(r"([,;:])\s*\x00\s*,\s*", r"\1 ", t)
    t = re.sub(r"\s*\x00\s*(?=[;,:]|%s)" % punto, "", t)
    t = re.sub(r"\s*\x00\s*(?=[\"”»)])", "", t)
    t = re.sub(r"\s*\x00\s*", " ", t)
    return t.strip()


def _registro_del_giorno_prima(da: dict, a: dict, pid: str):
    suff = pid.split("/", 1)[1]
    dentro = lambda k: k in (pid, suff) or k.startswith(pid + "/") or k.startswith(suff + "/")
    for k, v in da["provenienza"].items():
        if dentro(k):
            c = a["provenienza"].get(k)
            if isinstance(c, dict) and isinstance(v, dict) and set(c) == set(v) == {"nome"}:
                continue
            a["provenienza"][k] = v
    for d in da["dubbi"]:
        if dentro(d["dove"]) and d not in a["dubbi"] and not d["cosa"].startswith("rubrica tra parentesi nel corpo"):
            a["dubbi"].append(d)
    for chiave in (
        "allegati_apici",
        "allegati_sostituiti",
        "allegati_controllo",
        "allegati_rubrica_nel_pdf",
        "tabelle_unite",
        "testo_dai_metadati",
        "lettere_da_versione_precedente",
        "testo_da_atto_modificante",
        "tabelle_caratteri",
        "lacune_recuperate",
    ):
        if chiave in a:
            for k in [k for k in a[chiave] if dentro(k)]:
                del a[chiave][k]
        for k, v in da[chiave].items() if chiave in da else ():
            if dentro(k):
                a.setdefault(chiave, {})[k] = v
    for chiave in ("novelle", "paragrafi_uniti", "rinvii_riuniti", "voci_separate"):
        if chiave in a:
            a[chiave] = [x for x in a[chiave] if not dentro(x["id"])]
        nov = [x for x in da.get(chiave, []) if dentro(x["id"])]
        if nov:
            a.setdefault(chiave, []).extend(nov)
    usati = [x for x in da.get("allegati_dal_pdf", []) if "all-%s" % x == suff]
    if usati:
        a.setdefault("allegati_dal_pdf", []).extend(usati)
    if "altre_fonti" in a:
        a["altre_fonti"] = [x for x in a["altre_fonti"] if not any(dentro(d) for d in x["dove"])]
    for x in da.get("altre_fonti", []):
        if any(dentro(d) for d in x["dove"]):
            a.setdefault("altre_fonti", []).append(copy.deepcopy(x))
    for chiave in ("tabelle_formex", "formule_formex", "tabelle_da_immagine"):
        if chiave in a:
            a[chiave] = [x for x in a[chiave] if not any(dentro(d) for d in x["dove"])]
        for x in da.get(chiave, []):
            if any(dentro(d) for d in x["dove"]):
                a.setdefault(chiave, []).append(copy.deepcopy(x))
    if "pagine_geometriche" in a:
        a["pagine_geometriche"] = [x for x in a["pagine_geometriche"] if not dentro(x["dove"])]
    for x in da.get("pagine_geometriche", []):
        if dentro(x["dove"]):
            a.setdefault("pagine_geometriche", []).append(dict(x))
    if "aree_pdf" in a:
        a["aree_pdf"] = [x for x in a["aree_pdf"] if not any(dentro(d) for d in x["dove"])]
    for x in da.get("aree_pdf", []):
        if any(dentro(d) for d in x["dove"]):
            a.setdefault("aree_pdf", []).append(copy.deepcopy(x))


MOTIVO_D15 = (
    "D15: nessuna provenienza per la partizione nella versione del giorno prima (ne' propria ne' di un antenato "
    "ammesso): testo non confrontabile con la sua fonte, versione rossa"
)


def blocco_d15(interno: dict, nid: str, versione_prec) -> None:
    interno.setdefault("fermi_dichiarati", []).append(
        {"regola": "D15", "dove": nid, "versione_giorno_prima": versione_prec, "motivo": MOTIVO_D15}
    )


def _nodo_con_provenienza(prov: dict, nid: str, profilo: str | None = None) -> str:
    if nid in prov:
        return nid
    if profilo != "attachment_articolo":
        parti = nid.split("/")
        if len(parti) > 2 and parti[1].startswith("all-") and "/".join(parti[:2]) in prov:
            for n in range(len(parti) - 1, 1, -1):
                k = "/".join(parti[:n])
                if k in prov:
                    return k
        return nid
    k = nid
    while k not in prov and "/" in k:
        k = k.rsplit("/", 1)[0]
    return k if k in prov else nid


def registri_della_partizione(da: dict, pid: str, a: dict, usate: set | None = None) -> dict:
    atto, suff = pid.split("/", 1)
    dentro = lambda k: k in (pid, suff) or k.startswith(pid + "/") or k.startswith(suff + "/")
    pieno = lambda k: k if k.startswith(atto + "/") else "%s/%s" % (atto, k)
    sotto = lambda k, radici: any(pieno(k) == r or pieno(k).startswith(r + "/") for r in radici)
    annidate = [x for x in a.get("altre_fonti", []) if any(dentro(d) for d in x["dove"])]
    out = registri_vuoti()
    art_di = re.match(r"^(.*?/art-[^/]+)/", pid)
    for chiave in ("testo_fonte", "apparato"):
        for k, v in da[chiave].items():
            if dentro(k):
                dest = next((x["registri"] for x in annidate if sotto(k, x["dove"])), out)
                dest[chiave][k] = v
            elif (
                chiave == "apparato"
                and art_di
                and pieno(k) == art_di.group(1)
                and (usate is None or ("apparato", k) not in usate)
            ):
                out[chiave][k] = v
                if usate is not None:
                    usate.add(("apparato", k))
    from parser.lettori.akn import DETTAGLIO_RUBRICA_DAL_CONTENITORE, MOTIVO_RUBRICA_DAL_CONTENITORE

    m_art = re.match(r"^(.*?/art-[^/]+)/", pid)
    for chiave in ("scartato", "spostato"):
        for x in da.get(chiave, []):
            if chiave == "scartato" and m_art and x["dove"] == m_art.group(1) and x["motivo"] == "apparato_normattiva":
                if usate is None or id(x) not in usate:
                    out[chiave].append(dict(x))
                    if usate is not None:
                        usate.add(id(x))
                continue
            if not dentro(x["dove"]):
                continue
            if chiave == "spostato" and x["motivo"] == MOTIVO_RUBRICA_DAL_CONTENITORE:
                continue
            if (
                chiave == "scartato"
                and x["motivo"] == "rubrica_sostituita"
                and x["dettaglio"] == DETTAGLIO_RUBRICA_DAL_CONTENITORE
            ):
                continue
            if chiave == "scartato" and x["motivo"] == "rubrica_alternativa":
                continue
            dest = next((y["registri"] for y in annidate if sotto(x["dove"], y["dove"])), None)
            (dest if dest is not None else out)[chiave].append(x)
    return out


def _decorrenza_dichiarata(doc_id: str, vig: dict, pid: str, interno: dict) -> None:
    for c in (carica().get("vigenza") or {}).get("decorrenze_dichiarate") or []:
        if c["atto"] != doc_id:
            continue
        if vig.get("abrogato_da") == c["abrogato_da"] and vig.get("data_abrogazione") == c["data_letta"]:
            vig["data_abrogazione"] = c["data"]
            interno.setdefault("decorrenze_dichiarate_applicate", {})[c["data"]] = c["data_letta"]
            interno["dubbi"].append(
                {
                    "dove": pid,
                    "cosa": "decorrenza dell'abrogazione corretta da %s a %s da una "
                    "correzione dichiarata (configs vigenza.decorrenze_dichiarate): data_testo resta "
                    "la versione realmente letta (%s); motivo: %s; prova: %s"
                    % (c["data_letta"], c["data"], vig.get("data_testo"), c["motivo"], c["prova"]),
                }
            )
        else:
            interno["dubbi"].append(
                {
                    "dove": pid,
                    "cosa": "correzione dichiarata della decorrenza (configs "
                    "vigenza.decorrenze_dichiarate, atto %s, abrogato da %s, data letta %s) non "
                    "applicata: qui abrogato_da %s, data letta %s; motivo della voce: %s"
                    % (
                        c["atto"],
                        c["abrogato_da"],
                        c["data_letta"],
                        vig.get("abrogato_da"),
                        vig.get("data_abrogazione"),
                        c["motivo"],
                    ),
                }
            )


def applica(doc: dict, fonte: Fonte, lettore) -> dict:
    voci = trova(doc["partizioni"] + doc["allegati"])
    if not voci:
        return doc
    f = _file(fonte, doc["id"])
    if not f.exists():
        raise DatoMancante(
            "%s: date di abrogazione non in cache: lanciare python -m parser.vigenza --risali" % doc["id"]
        )
    cache = json.loads(f.read_text(encoding="utf-8"))["voci"]
    interno = doc["_interno"]
    sost = interno.setdefault("sostituzioni", [])
    docs = {}

    def versione(v):
        if v not in docs:
            from parser.lettori.akn import LettoreAKN

            d = LettoreAKN(lettore.atto, fonte, vigenza=v, grezzo=True).leggi()
            docs[v] = (d, _indice(d))
        return docs[v]

    for ciclo in range(10):
        voci = trova(doc["partizioni"] + doc["allegati"])
        if not voci:
            break
        usate_per_versione = {}
        for voce in voci:
            e = cache.get(chiave(voce)) or {}
            pos = _padre_e_indice(doc, voce["id"])
            if pos is None:
                continue
            lista, i = pos
            nodo = lista[i]
            ok = e.get("esito") == "ok"
            vig = {
                "stato": "abrogato",
                "data_testo": None,
                "abrogato_da": e.get("abrogato_da") if ok else abrogato_da(_testo_segnaposto(nodo, voce)),
                "data_abrogazione": _iso(e.get("data")) if ok else None,
            }
            if ok and e.get("nota"):
                interno["dubbi"].append({"dove": voce["id"], "cosa": "data di abrogazione: " + e["nota"]})
            corrente = abrogato_da(_testo_segnaposto(nodo, voce))
            if ok and corrente and e.get("abrogato_da") and corrente != e["abrogato_da"]:
                interno.setdefault("vigenza_due_fonti", []).append(
                    {
                        "id": voce["id"],
                        "alla_data": {
                            "data": _iso(e.get("data")),
                            "abrogato_da": e["abrogato_da"],
                            "versione": e.get("espressione_d"),
                        },
                        "versione_corrente": {"abrogato_da": corrente, "dicitura": _testo_segnaposto(nodo, voce)},
                    }
                )
            if voce["tipo"] == "partizione":
                diviso = False
                if ok:
                    dp, idx = versione(e["vigenza_prec"])
                    nuovo = copy.deepcopy(idx[voce["id"]])
                    vig["data_testo"] = e["espressione_prec"]
                    _decorrenza_dichiarata(doc["id"], vig, voce["id"], interno)
                    _registro_del_giorno_prima(dp["_interno"], interno, voce["id"])
                    reg = registri_della_partizione(
                        dp["_interno"], voce["id"], interno, usate_per_versione.setdefault(e["vigenza_prec"], set())
                    )
                    suff = voce["id"].split("/", 1)[1]
                    if suff in ["all-%s" % n for n in dp["_interno"].get("allegati_dal_pdf", [])]:
                        if reg["testo_fonte"] or reg["apparato"]:
                            raise ValueError("%s: allegato dal PDF con testo_fonte o apparato dall'AKN" % voce["id"])
                        for k in ("scartato", "spostato"):
                            interno.setdefault(k, []).extend(reg[k])
                    else:
                        prov_dp = dp["_interno"]["provenienza"]
                        k_prov = _nodo_con_provenienza(
                            prov_dp, voce["id"], (getattr(lettore, "atto", None) or {}).get("profilo_ricerca")
                        )
                        if k_prov not in prov_dp:
                            blocco_d15(interno, voce["id"], e["vigenza_prec"])
                        elif (
                            k_prov == voce["id"]
                            and prov_dp[k_prov] == PROV_CONTENITORE_RICERCA
                            and nuovo.get("figli")
                            and all(f.get("id") in prov_dp for f in nuovo["figli"])
                        ):
                            _voci_per_articolo(
                                interno,
                                doc["id"],
                                nuovo,
                                prov_dp,
                                reg,
                                fonte.file_akn(doc["sorgente"]["codice_redazionale"], e["vigenza_prec"]),
                            )
                            diviso = True
                        else:
                            punto = nel_file(prov_dp[k_prov])
                            registra_altra_fonte(
                                interno,
                                doc["id"],
                                [voce["id"]],
                                fonte.file_akn(doc["sorgente"]["codice_redazionale"], e["vigenza_prec"]),
                                punto,
                                "versione_giorno_prima",
                                reg,
                                da=_prima_riga(nuovo, dp["_interno"]["testo_fonte"])
                                if _punto_condiviso(prov_dp, voce["id"], punto)
                                else None,
                            )
                        rdc = (
                            dp["_interno"]["rubriche_dal_contenitore"]
                            if "rubriche_dal_contenitore" in dp["_interno"]
                            else {}
                        )
                        sostituite = (
                            dp["_interno"]["rubriche_sostituite"] if "rubriche_sostituite" in dp["_interno"] else {}
                        )
                        if voce["id"] in rdc and voce["id"] not in sostituite:
                            registra_altra_fonte(
                                interno,
                                doc["id"],
                                [voce["id"]],
                                fonte.file_akn(doc["sorgente"]["codice_redazionale"], e["vigenza_prec"]),
                                rdc[voce["id"]],
                                "versione_giorno_prima",
                                registri_vuoti(),
                                parte="intestazione",
                            )
                    testo_fonte = {
                        k: v
                        for k, v in dp["_interno"]["testo_fonte"].items()
                        if k == voce["id"] or k.startswith(voce["id"] + "/")
                    }
                    rs = {
                        k: v
                        for k, v in (dp["_interno"].get("rubriche_sostituite") or {}).items()
                        if k == voce["id"] or k.startswith(voce["id"] + "/")
                    }
                    if rs:
                        interno.setdefault("rubriche_sostituite", {}).update(rs)
                        for k, v in rs.items():
                            interno["dubbi"].append(
                                {
                                    "dove": k,
                                    "cosa": "rubrica tra parentesi nel corpo (versione "
                                    "del giorno prima): «%s»; quella letta prima («%s») in _interno"
                                    % (v["rubrica"][:50], (v["heading"] or "")[:50]),
                                }
                            )
                else:
                    nuovo = {k: nodo[k] for k in ("id", "tipo", "num", "etichetta", "rubrica") if k in nodo}
                    nuovo["figli"] = []
                    testo_fonte = {}
                    lettore.b.interno["dubbi"].append(
                        {
                            "dove": voce["id"],
                            "cosa": "abrogato: data e testo "
                            "precedente non trovati (%s)" % (e.get("esito") or "non in cache"),
                        }
                    )
                nuovo["vigenza"] = vig
                lista[i] = nuovo
                for dove, pezzo in (
                    _pezzi_per_articolo(nodo, voce["id"])
                    if diviso
                    else [
                        (voce["id"], x)
                        for x in (_testi_ed_etichette(nodo) if ok else [" ".join(_testi_usciti(nodo, nuovo))])
                    ]
                ):
                    registra_scarto(
                        interno,
                        doc["id"],
                        dove,
                        pezzo,
                        "segnaposto_abrogazione",
                        "segnaposto di abrogazione di Normattiva: al suo posto il testo del giorno prima (D1)"
                        if ok
                        else "segnaposto di abrogazione di Normattiva: testo precedente non trovato",
                    )
                _pota_spostati(interno, voce["id"], nuovo, tutti=ok)
                sost.append(
                    {
                        "id": voce["id"],
                        "tipo": "partizione",
                        "originale": nodo,
                        "versione_prec": e.get("vigenza_prec"),
                        "testo_fonte_prec": testo_fonte,
                    }
                )
            elif voce["tipo"] == "contenitore":
                orig = nodo.get("rubrica")
                if ok:
                    dpc, idxc = versione(e["vigenza_prec"])
                    nodo["rubrica"] = idxc[voce["id"]].get("rubrica")
                    vig["data_testo"] = e["espressione_prec"]
                    registra_altra_fonte(
                        interno,
                        doc["id"],
                        [voce["id"]],
                        fonte.file_akn(doc["sorgente"]["codice_redazionale"], e["vigenza_prec"]),
                        nel_file(dpc["_interno"]["provenienza"][voce["id"]]),
                        "versione_giorno_prima",
                        dict(
                            registri_vuoti(),
                            testo_fonte={
                                k: v
                                for k, v in dpc["_interno"]["testo_fonte"].items()
                                if k == voce["id"] and "rubrica" in v
                            },
                        ),
                        parte="rubrica",
                    )
                else:
                    nodo["rubrica"] = _rx("contenitore").sub("", orig).strip() or None
                    interno["dubbi"].append(
                        {
                            "dove": voce["id"],
                            "cosa": "contenitore abrogato: rubrica "
                            "precedente non trovata (%s)" % (e.get("esito") or "non in cache"),
                        }
                    )
                nodo["vigenza"] = vig
                registra_scarto(
                    interno,
                    doc["id"],
                    voce["id"],
                    orig if ok else (_rx("contenitore").search(orig).group(0) if orig else ""),
                    "segnaposto_abrogazione",
                    "rubrica del contenitore con il segnaposto di abrogazione di Normattiva (D1)"
                    if ok
                    else "segnaposto di abrogazione di Normattiva nella rubrica del contenitore",
                )
                sost.append({"id": voce["id"], "tipo": "contenitore", "originale": {"rubrica": orig}})
            else:
                orig = {voce["campo"]: copy.deepcopy(nodo.get(voce["campo"]))}
                if voce["campo"] in ("testo", "rubrica"):
                    nodo[voce["campo"]] = _togli_frammento(nodo[voce["campo"]], voce["frammento"]) or None
                    if nodo["tipo"] == "novella" and nodo["testo"]:
                        nodo["testo"], nude = _senza_etichette_nude(nodo["testo"])
                        for x in nude:
                            registra_scarto(
                                interno,
                                doc["id"],
                                voce["id"],
                                x,
                                "segnaposto_abrogazione",
                                "etichetta della parte soppressa rimasta sola nella novella (D1)",
                            )
                else:
                    nodo["celle"] = [
                        [_togli_frammento(c, voce["frammento"]) if voce["frammento"] in c else c for c in r]
                        for r in nodo["celle"]
                    ]
                v0 = nodo.setdefault("vigenza", {"stato": "vigente", "data_testo": None, "abrogato_da": None})
                v0.setdefault("modifiche", []).append(
                    {
                        "tipo": _tipo_frammento(voce["frammento"]),
                        "data": _iso(e.get("data")) if ok else None,
                        "abrogato_da": vig["abrogato_da"],
                    }
                )
                if not ok:
                    interno["dubbi"].append(
                        {
                            "dove": voce["id"],
                            "cosa": "parte soppressa: data non trovata (%s)" % (e.get("esito") or "non in cache"),
                        }
                    )
                registra_scarto(
                    interno,
                    doc["id"],
                    voce["id"],
                    voce["frammento"],
                    "segnaposto_abrogazione",
                    "parte soppressa di Normattiva tolta dal testo vigente (D1)",
                )
                sost.append({"id": voce["id"], "tipo": "frammento", "originale": orig})
    rimasti = trova(doc["partizioni"] + doc["allegati"])
    if rimasti:
        raise RuntimeError(
            "%s: segnaposto rimasti dopo la sostituzione: %s" % (doc["id"], [chiave(v) for v in rimasti][:5])
        )
    return doc


MESI = (
    "gennaio",
    "febbraio",
    "marzo",
    "aprile",
    "maggio",
    "giugno",
    "luglio",
    "agosto",
    "settembre",
    "ottobre",
    "novembre",
    "dicembre",
)


def _con_vigenza(nodi):
    for n in nodi:
        if n["tipo"] in ("articolo", "allegato"):
            yield n
        yield from _con_vigenza(n.get("figli") or [])


def articolo_abrogante(estremi: dict, atto_id: str | None, fonte: Fonte) -> str | None:
    if not atto_id or not estremi.get("data") or not estremi.get("numero"):
        return None
    try:
        xml, _ = fonte.akn(atto_id)
    except (DatoMancante, KeyError):
        return None
    a, m, g = (int(x) for x in estremi["data"].split("-"))
    cit = re.compile(
        r"\b%d°?\s+%s\s+%d\s*,\s*n\.\s*%s\b" % (g, MESI[m - 1], a, re.escape(str(estremi["numero"]))), re.I
    )
    trovati = []
    for art in ET.fromstring(xml).iter(NS + "article"):
        blocchi = list(art.iter(NS + "paragraph")) or [art]
        testi = [re.sub(r"\s+", " ", " ".join(b.itertext())) for b in blocchi]
        if any(cit.search(t) and re.search(r"\babrogat", t, re.I) for t in testi):
            num = art.find(NS + "num")
            m_num = re.search(r"(\d+(?:-?\w+)?)", "".join(num.itertext())) if num is not None else None
            if m_num:
                trovati.append(m_num.group(1))
    return trovati[0] if len(trovati) == 1 else None


def _versione_con_preambolo(fonte: Fonte, codice: str, corrente: str) -> str | None:
    import xml.etree.ElementTree as ET

    for f in sorted(fonte.cartella.glob("%s_*.xml" % codice), reverse=True):
        v = f.stem.split("_")[1]
        if v >= corrente:
            continue
        pre = ET.parse(f).getroot().find(".//{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}preamble")
        if pre is not None and "".join(pre.itertext()).strip():
            return v
    return None


def preambolo_alla_data(doc: dict, fonte: Fonte, lettore) -> None:
    interno = doc["_interno"]
    for i, nodo in enumerate(list(doc["partizioni"])):
        if nodo["tipo"] != "preambolo" or nodo["figli"] or nodo.get("testo"):
            continue
        data_testo = (doc.get("vigenza") or {}).get("data_testo")
        if data_testo:
            v = data_testo.replace("-", "")
        else:
            v = _versione_con_preambolo(
                fonte, doc["sorgente"]["codice_redazionale"], doc["sorgente"]["vigenza_richiesta"].replace("-", "")
            )
            if v is None:
                doc["partizioni"].remove(nodo)
                interno["dubbi"].append(
                    {"dove": nodo["id"], "cosa": "preambolo vuoto e nessuna versione in cache che lo abbia: tolto"}
                )
                continue
        from parser.lettori.akn import LettoreAKN

        dp = LettoreAKN(lettore.atto, fonte, vigenza=v, grezzo=True).leggi()
        prec = next((n for n in dp["partizioni"] if n["id"] == nodo["id"]), None)
        if prec is None or not prec["figli"]:
            doc["partizioni"].remove(nodo)
            interno["dubbi"].append(
                {"dove": nodo["id"], "cosa": "preambolo vuoto anche nella versione del giorno prima (%s): tolto" % v}
            )
            continue
        nuovo = copy.deepcopy(prec)
        doc["partizioni"][doc["partizioni"].index(nodo)] = nuovo
        _registro_del_giorno_prima(dp["_interno"], interno, nodo["id"])
        registra_altra_fonte(
            interno,
            doc["id"],
            [nodo["id"]],
            fonte.file_akn(doc["sorgente"]["codice_redazionale"], v),
            nel_file(dp["_interno"]["provenienza"][nodo["id"]]),
            "preambolo_altra_versione",
            registri_della_partizione(dp["_interno"], nodo["id"], interno),
        )
        testo_fonte = {
            k: x for k, x in dp["_interno"]["testo_fonte"].items() if k == nodo["id"] or k.startswith(nodo["id"] + "/")
        }
        interno.setdefault("sostituzioni", []).append(
            {
                "id": nodo["id"],
                "tipo": "partizione",
                "originale": nodo,
                "versione_prec": v,
                "testo_fonte_prec": testo_fonte,
            }
        )
        interno["dubbi"].append(
            {
                "dove": nodo["id"],
                "cosa": "preambolo vuoto nella versione corrente: preso "
                "dalla versione %s (%s)"
                % (v, "giorno prima dell'abrogazione" if data_testo else "la più recente in cache che ce l'ha"),
            }
        )


def intestazione_allegato(testo: str, nodo: dict) -> bool:
    from parser.lettori.akn import forma_ricerca

    t = " ".join((testo or "").split()).rstrip(" .")
    if not t or "((" in t:
        return False
    et = " ".join((nodo.get("etichetta") or "").split()).rstrip(" .")
    return bool(
        forma_ricerca(t)
        or re.match(carica()["normattiva"]["intestazione_altro_nome"], t)
        or (et and t.lower() == et.lower())
    )


def allegato_intestazione_e_abrogati(nodo: dict) -> list | None:
    if (
        nodo.get("tipo") != "allegato"
        or (nodo.get("vigenza") or {}).get("stato") == "abrogato"
        or nodo.get("rubrica")
        or nodo.get("celle")
    ):
        return None
    figli = nodo.get("figli") or []
    if len(figli) < 2:
        return None
    h, resto = figli[0], figli[1:]
    if (
        h.get("tipo") != "paragrafo"
        or h.get("figli")
        or h.get("celle")
        or h.get("vigenza")
        or not intestazione_allegato(h.get("testo"), nodo)
    ):
        return None
    if all(
        f.get("tipo") not in ("articolo", "allegato")
        and not f.get("figli")
        and (f.get("vigenza") or {}).get("stato") == "abrogato"
        for f in resto
    ):
        return resto
    return None


RX_NOME_ARTICOLO_ANNESSO = re.compile(r"^(?P<sez>.*)-art\.\s*(?P<num>\S+(?:\s+\S+)?)\s*$")


def intestazione_articolo_annesso(testo: str, nome: str, num: str) -> bool:
    t = re.sub(r"\s+", "", testo or "").lower()
    n = re.sub(r"\s+", "", nome or "").lower()
    if t and n and t.rstrip(".") == n:
        return True
    pezzi = (num or "").split()
    if not pezzi:
        return False
    return bool(
        re.fullmatch(r"\s*art(?:icolo)?\.?\s*%s\s*\.?\s*" % r"\s+".join(re.escape(x) for x in pezzi), testo or "", re.I)
    )


def articoli_annesso_abrogati(doc: dict) -> None:
    interno = doc["_interno"]
    if interno.get("profilo_ricerca") != "attachment_articolo":
        return
    prov = interno.get("provenienza") or {}
    idx = _indice(doc)
    annessi = {}
    for cid_, pv in prov.items():
        c = idx.get(cid_)
        if pv != PROV_CONTENITORE_RICERCA or c is None:
            continue
        for f in c.get("figli") or []:
            nome = (prov.get(f["id"]) or {}).get("nome")
            m = RX_NOME_ARTICOLO_ANNESSO.match(nome or "")
            if f.get("tipo") == "articolo" and m:
                annessi[f["id"]] = {"nome": nome, "num": m.group("num")}
    out = {}
    for aid, info in annessi.items():
        n = idx[aid]
        v = n.get("vigenza") or {}
        if v.get("stato") == "abrogato":
            out[aid] = {
                "abrogato_da": v.get("abrogato_da"),
                "data_abrogazione": v.get("data_abrogazione"),
                "origine": "segnaposto_nell_articolo",
            }
            continue
        figli = n.get("figli") or []
        if len(figli) < 2 or n.get("celle"):
            continue
        h, resto = figli[0], figli[1:]
        if (
            h.get("tipo") != "paragrafo"
            or h.get("figli")
            or h.get("celle")
            or (h.get("vigenza") or {}).get("stato", "vigente") != "vigente"
            or not intestazione_articolo_annesso(h.get("testo"), info.get("nome"), info.get("num"))
        ):
            continue
        if not all((f.get("vigenza") or {}).get("stato") == "abrogato" for f in resto):
            continue
        date_ = [f["vigenza"].get("data_abrogazione") for f in resto if f["vigenza"].get("data_abrogazione")]
        d = max(date_) if date_ else None
        ultimi = [f for f in resto if f["vigenza"].get("data_abrogazione") == d] if d else resto
        ab = {f["vigenza"].get("abrogato_da") for f in ultimi if f["vigenza"].get("abrogato_da")}
        ab = next(iter(ab)) if len(ab) == 1 else None
        prima = n.get("vigenza")
        n["vigenza"] = {
            "stato": "abrogato",
            "data_testo": ultimi[0]["vigenza"].get("data_testo"),
            "abrogato_da": ab,
            "data_abrogazione": d,
        }
        out[aid] = {"abrogato_da": ab, "data_abrogazione": d, "origine": "paragrafi_abrogati", "vigenza_prima": prima}
    if out:
        interno["articoli_annesso_abrogati"] = out


RX_APPARATO_ANNESSO = re.compile(r"^(?:-{6,}|AGGIORNAMENTO\b)")
RX_RUMORE_IN_TESTA = re.compile(r"^[\s>.;:\-–]*")
RX_RICHIAMO_NOTA = re.compile(r"\(\(\s*\d+[a-z]?\s*\)\)")
RX_BLOCCO_SEGNAPOSTO = re.compile(r"\(\((?:[^()]|\([^()]*\))*?\)\)")
RX_ABROGAZIONE_NEL_BLOCCO = re.compile(r"\b(?:ABROGAT|SOPPRESS)[OAIE]\b")
RX_CONFERMA_ABROGAZIONE = re.compile(r"\bHA\s+CONFERMATO\s+[Ll]['\u2019]ABROGAZIONE\b")
RX_SEPARATORE_SEGNAPOSTO = re.compile(r"[\s.;,]*")


def solo_segnaposto(residuo: str) -> bool:
    pos, n = 0, 0
    while True:
        pos = RX_SEPARATORE_SEGNAPOSTO.match(residuo, pos).end()
        if pos >= len(residuo):
            return n > 0
        b = RX_BLOCCO_SEGNAPOSTO.match(residuo, pos)
        if not b or not (RX_ABROGAZIONE_NEL_BLOCCO.search(b.group(0)) or RX_CONFERMA_ABROGAZIONE.search(b.group(0))):
            return False
        pos = b.end()
        n += 1


RX_COME_MODIFICATO = re.compile(r"\bCOME\s+MODIFICAT[OAIE]\b")
RX_PRIMO_ABROGANTE = re.compile(
    r"\b(?:ABROGAT|SOPPRESS)[OAIE]\s+(?:(?:DAL(?:L['\u2019]\s*)?|DALLA|DAI|DALLE|DA)\s+)?[A-Z][A-Z.'\u2019\s-]*?\s*\d{1,"
    r"2}\s*[\u00b0\u00ba]?\s+"
    r"[A-Za-z]+\s+\d{4}\s*,?\s*N\s*\.\s*(?:\d+|(?P<romano>[IVXLCDM]+)\s*\(\s*\d+\s*\))",
    re.I,
)


def primo_abrogante(residuo: str):
    m = RX_PRIMO_ABROGANTE.search(residuo or "")
    return (m.group(0), bool(m.group("romano"))) if m else (None, False)


def segnali_segnaposto(residuo: str) -> dict:
    return {
        "come_modificato": bool(RX_COME_MODIFICATO.search(residuo or "")),
        "serie_romana": primo_abrogante(residuo)[1],
    }


def _alnum_senza_accento(c: str) -> str:
    return (
        "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)).lower()
        if c.isalnum()
        else ""
    )


def fine_intestazione_annesso(nome: str, testo: str, num: str) -> int:
    comp = "".join(_alnum_senza_accento(c) for c in (nome or ""))
    i = j = 0
    while j < len(comp) and i < len(testo):
        a = _alnum_senza_accento(testo[i])
        if not a:
            i += 1
            continue
        if comp[j : j + len(a)] != a:
            break
        i += 1
        j += len(a)
    if comp and j >= len(comp):
        if i < len(testo) and testo[i] in "'\u2019`" and any(ord(c) > 127 for c in nome):
            i += 1
        ultimo = max((k for k, ch in enumerate(nome) if ch.isalnum()), default=-1)
        for ch in re.sub(r"\s+", "", nome[ultimo + 1 :]):
            while i < len(testo) and testo[i].isspace():
                i += 1
            if i < len(testo) and testo[i] == ch:
                i += 1
            else:
                break
        return i + re.match(r"\s*\.?", testo[i:]).end()
    if num:
        parti = [re.escape(p) for p in re.split(r"[\s\-]+", num.rstrip(".")) if p]
        n_ = r"[\s\-]*".join(parti) if parti else r"\S+"
    else:
        n_ = r"\S+"
    m = re.match(r"^\s*(?:ART(?:ICOLO)?\.?\s*%s\b\.?)" % n_, testo, re.I)
    return m.end() if m else 0


def segnaposto_solo_articolo_annesso(righe_grezze: list, nome: str, num: str) -> dict | None:
    rr = []
    for r in righe_grezze:
        if RX_APPARATO_ANNESSO.match(r):
            break
        rr.append(r)
    testo = RX_RUMORE_IN_TESTA.sub("", " ".join(rr))
    res = testo[fine_intestazione_annesso(nome, testo, num) :].strip()
    res = RX_RICHIAMO_NOTA.sub(" ", res).strip()
    if not res or not solo_segnaposto(res):
        return None
    sg = segnali_segnaposto(res)
    frammento, _ = primo_abrogante(res)
    ab = None if sg["serie_romana"] else ((abrogato_da(frammento) if frammento else None) or abrogato_da(res))
    return {"abrogato_da": ab, "residuo": res[:400], **sg}


def articoli_annesso_solo_segnaposto(doc: dict) -> None:
    interno = doc["_interno"]
    sorgente = interno.get("annessi_solo_segnaposto")
    if not sorgente:
        return
    idx = _indice(doc)
    a3 = {c["id"] for c in interno.get("vigenza_dal_contenitore") or []}
    out = interno.get("articoli_annesso_abrogati") or {}
    segn = {}
    for aid, x in sorgente.items():
        n = idx.get(aid)
        if n is None or n.get("tipo") != "articolo":
            continue
        segn[aid] = {
            "abrogato_da": None if x.get("serie_romana") else x.get("abrogato_da"),
            "come_modificato": bool(x.get("come_modificato")),
            "serie_romana": bool(x.get("serie_romana")),
        }
        seg = {k: True for k in ("come_modificato", "serie_romana") if x.get(k)}
        if aid in out:
            out[aid].update(seg)
            if seg.get("serie_romana"):
                out[aid]["abrogato_da"] = None
                if isinstance(n.get("vigenza"), dict):
                    n["vigenza"] = dict(n["vigenza"], abrogato_da=None)
            continue
        prima = n.get("vigenza")
        v = prima or {}
        if v.get("stato") == "abrogato" and aid not in a3:
            ab = None if seg.get("serie_romana") else v.get("abrogato_da")
            if seg.get("serie_romana"):
                n["vigenza"] = dict(v, abrogato_da=None)
            out[aid] = {
                "abrogato_da": ab,
                "data_abrogazione": v.get("data_abrogazione"),
                "origine": "segnaposto_nell_articolo",
                **seg,
            }
            continue
        ab = (
            None if seg.get("serie_romana") else (x.get("abrogato_da") or (v.get("abrogato_da") if aid in a3 else None))
        )
        n["vigenza"] = {
            "stato": "abrogato",
            "data_testo": v.get("data_testo"),
            "abrogato_da": ab,
            "data_abrogazione": None,
        }
        out[aid] = {
            "abrogato_da": ab,
            "data_abrogazione": None,
            "origine": "segnaposto_nella_fonte",
            "vigenza_prima": prima,
            **seg,
        }
    if segn:
        interno["annessi_segnali"] = segn
    if out:
        interno["articoli_annesso_abrogati"] = out


def stato_atto(doc: dict, fonte: Fonte) -> dict | None:
    nodi, solo_intestazione = [], []
    for n in _con_vigenza(doc["partizioni"] + doc["allegati"]):
        resto = allegato_intestazione_e_abrogati(n)
        nodi.extend(resto if resto is not None else [n])
        if resto is not None:
            solo_intestazione.append(n["id"])
    if solo_intestazione and nodi and all((n.get("vigenza") or {}).get("stato") == "abrogato" for n in nodi):
        doc["_interno"]["allegati_solo_intestazione"] = solo_intestazione
    if not nodi or any((n.get("vigenza") or {}).get("stato") != "abrogato" for n in nodi):
        return None
    date_ = [n["vigenza"].get("data_abrogazione") for n in nodi if n["vigenza"].get("data_abrogazione")]
    d = max(date_) if date_ else None
    da = sorted(
        {
            n["vigenza"].get("abrogato_da")
            for n in nodi
            if n["vigenza"].get("data_abrogazione") == d and n["vigenza"].get("abrogato_da")
        }
    )
    letta = (doc["_interno"].get("decorrenze_dichiarate_applicate") or {}).get(d, d) if d else None
    v = {
        "stato": "abrogato",
        "data_testo": _iso(giorno_prima(letta.replace("-", ""))) if letta else None,
        "abrogato_da": da[0] if len(da) == 1 else None,
        "data_abrogazione": d,
    }
    v["articolo_abrogante"] = articolo_abrogante(doc["estremi"], v["abrogato_da"], fonte)
    doc["_interno"]["dubbi"].append(
        {
            "dove": "atto",
            "cosa": "atto abrogato per intero (ogni articolo e allegato "
            "abrogato): dal %s, atti dell'ultima abrogazione %s, articolo %s" % (d, da, v["articolo_abrogante"]),
        }
    )
    if not d:
        doc["_interno"]["dubbi"].append(
            {
                "dove": "atto",
                "cosa": "atto abrogato per intero: data di abrogazione NON "
                "DISPONIBILE (data_abrogazione e data_testo restano null)",
            }
        )
    ab = v["abrogato_da"]
    if ab and d:
        dp = min(
            n["vigenza"]["data_abrogazione"]
            for n in nodi
            if n["vigenza"].get("abrogato_da") == ab and n["vigenza"].get("data_abrogazione")
        )
        if dp < d:
            v["data_abrogazione_parziale"] = dp
            v["abrogato_parzialmente_da"] = ab
            doc["_interno"]["dubbi"].append(
                {
                    "dove": "atto",
                    "cosa": "abrogazione parziale: lo stesso atto %s abroga "
                    "la parte principale dal %s e l'ultima parte dal %s "
                    "(data_abrogazione_parziale, regola v14e)" % (ab, dp, d),
                }
            )
    return v


def espressione_del_giorno_prima(doc: dict, fonte: Fonte, lettore) -> None:
    va = doc.get("vigenza") or {}
    d = va.get("data_abrogazione")
    s = doc["sorgente"]
    if va.get("stato") != "abrogato" or not d or not s.get("data_espressione") or s["data_espressione"] <= d:
        return
    v = giorno_prima(d.replace("-", ""))
    prima = lettore.versione(v)
    ultima = (s["data_espressione"], s["sha256"])
    doc["_interno"]["espressione_ultima"] = {"data_espressione": ultima[0], "sha256": ultima[1]}
    s["data_espressione"], s["sha256"] = prima.data_espressione, prima.sha256
    doc["_interno"]["dubbi"].append(
        {
            "dove": "atto",
            "cosa": "atto abrogato dal %s, ma l'ultima espressione (%s) e "
            "posteriore: la sorgente dichiara l'espressione in vigore il %s (%s, sha256 %s) "
            "(regola D3 ristretta)" % (d, ultima[0], _iso(v), prima.data_espressione, prima.sha256[:12]),
        }
    )


def _tipo_frammento(fr: str) -> str:
    m = re.search(r"(PERIOD|PAROL|NUMER|LETTER|COMM|CAPOVERS)\w*\s+(ABROGAT|SOPPRESS)", fr)
    if not m:
        return "parte soppressa"
    nome = {
        "PERIOD": "periodo",
        "PAROL": "parole",
        "NUMER": "numero",
        "LETTER": "lettera",
        "COMM": "comma",
        "CAPOVERS": "capoverso",
    }[m.group(1)]
    return "%s %s" % (nome, "abrogato" if m.group(2) == "ABROGAT" else "soppresso")


def main(argv=None):
    ap = argparse.ArgumentParser(description="date di abrogazione per partizione (D1 esteso)")
    ap.add_argument("--risali", action="store_true")
    ap.add_argument("--atto", nargs="*")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if a.risali:
        risali_tutti(a.atto)
    return 0


if __name__ == "__main__":
    sys.exit(main())
