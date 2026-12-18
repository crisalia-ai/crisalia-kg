"""Turns the parser output of every version into one history per act: intervals, events, amendments, citations."""

import collections
import gzip
import hashlib
import json
import os
import re
from datetime import datetime, timedelta
from xml.etree import ElementTree as ET

VERSIONE_SCHEMA = "crisalia-storico/1"
DATA_MINIMA = "1861-01-01"
NS_AKN = "{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}"


def _g(s):
    return datetime.strptime(s.replace("-", ""), "%Y%m%d").date()


def iso(s):
    if not s:
        return None
    s = s.replace("-", "")
    return "%s-%s-%s" % (s[:4], s[4:6], s[6:8])


def giorno_prima(s):
    return (_g(s) - timedelta(days=1)).isoformat()


def _norm_tipo(t):
    return re.sub(r"[^a-z]", "", t.lower())


def mappa_tipi():
    from ricerca_normattiva.reading import TIPI

    m = {_norm_tipo(k): v[0] for k, v in TIPI.items()}
    m.update(
        {
            "decretolegge": "dl",
            "decretolegislativo": "dlgs",
            "regiodecreto": "rd",
            "regiodecretolegge": "rdl",
            "decretodelpresidentedellarepubblica": "dpr",
            "decretopresidentedellarepubblica": "dpr",
            "decretodelpresidentedelconsigliodeiministri": "dpcm",
            "decretoministeriale": "dm",
            "legge": "legge",
            "leggecostituzionale": "lcost",
            "costituzione": "cost",
            "regiodecretolegislativo": "rdlgs",
            "decretolegislativoluogotenenziale": "dlgslgt",
            "decretoleggeluogotenenziale": "dllgt",
            "decretoluogotenenziale": "dluog",
            "decretolegislativodelcapoprovvisoriodellostato": "dlcps",
            "decretodelcapoprovvisoriodellostato": "dcps",
            "decretoreale": "dreale",
            "codicecivile": "rd",
            "codiceproceduracivile": "rd",
            "codicepenale": "rd",
            "codiceprocedurapenale": "dpr",
            "codicedellanavigazione": "rd",
            "direttivaue": "dir",
        }
    )
    return m


_TIPI = None


def tipo_id(t):
    global _TIPI
    if _TIPI is None:
        _TIPI = mappa_tipi()
    return _TIPI.get(_norm_tipo(t))


def id_canonico(tipo, data, numero):
    if re.fullmatch(r"\d{4}", data or ""):
        return "%s-%s-%s" % (tipo, data, numero) if re.fullmatch(r"[1-9]\d*", numero or "") else None
    d = iso(data)
    if re.fullmatch(r"[1-9]\d*", numero or ""):
        return "%s-%s-%s" % (tipo, d[:4], numero)
    return "%s-%s" % (tipo, d)


RX_AKN = re.compile(r"^/akn/it/act/([^/]+)/[^/]+/(\d{4}(?:-\d{2}-\d{2})?)/([^/!#]+)(?:/[^#]*)?(?:#(.*))?$")
RX_URN = re.compile(r"^urn:nir:[^:]+:([^:]+):(\d{4}-\d{2}-\d{2});([^#@~]+)(?:[@~][^#]*)?(?:#(.*))?$")


def atto_da_href(h):
    h = (h or "").strip()
    m = RX_AKN.match(h) or RX_URN.match(h)
    if not m:
        return None
    t = tipo_id(m.group(1))
    if not t:
        return None
    num = m.group(3).strip()
    i = id_canonico(t, m.group(2), num)
    return (i, (m.group(4) or "")) if i else None


_LAT = (
    r"(?:-?(bis|ter|quater|quinquies|sexies|septies|octies|novies|nonies|decies|undecies|duodecies|terdecies|"
    r"quaterdecies|quinquiesdecies))?(?![a-z])"
)
RX_ART = re.compile(r"art_?(\d+)" + _LAT, re.I)
RX_COM = re.compile(r"com_?(\d+)" + _LAT, re.I)
RX_LET = re.compile(r"let_?([a-z]+)", re.I)
RX_ALL = re.compile(r"(?:all|annesso)_?([0-9a-z]+)", re.I)


def rf_da_frammento(ref_id, fr):
    rf = {"ref_id": ref_id}
    fr = fr or ""
    a = RX_ART.search(fr)
    if a:
        rf["articolo"] = a.group(1) + (a.group(2) or "").lower()
        c = RX_COM.search(fr)
        if c:
            rf["comma"] = c.group(1) + (c.group(2) or "").lower()
        l_ = RX_LET.search(fr)
        if l_:
            rf["lettera"] = l_.group(1)
    else:
        al = RX_ALL.search(fr)
        if al and fr.lower().startswith(("all", "annesso")):
            rf["allegato"] = al.group(1)
    return rf


def canonico_del_contesto(ctx):
    if "id_canonico" not in ctx:
        e = json.load(open(ctx["L"] + "/registro.yaml", encoding="utf-8"))["atti"][0]["estremi"]
        ctx["id_canonico"] = id_canonico(e["tipo"], e["data"], e["numero"])
    return ctx["id_canonico"]


def _impronta(t):
    return hashlib.blake2b(json.dumps(t, ensure_ascii=False).encode("utf-8"), digest_size=8).hexdigest()


def _partizioni(doc, canon):
    out = {}
    pre = doc["id"]

    def cid(x):
        return canon + x[len(pre) :] if x.startswith(pre) else x

    def giu(lst, padre, eredita):
        for n in lst or []:
            v = n.get("vigenza")
            if eredita is not None and (not v or (v.get("stato") or "vigente") == "vigente"):
                v = dict(eredita, modifiche=(v or {}).get("modifiche")) if (v or {}).get("modifiche") else dict(eredita)
            out[cid(n["id"])] = [
                n.get("tipo"),
                n.get("num"),
                n.get("etichetta"),
                n.get("rubrica"),
                n.get("testo"),
                n.get("celle"),
                v,
                padre,
            ]
            nuova = eredita
            if eredita is None and v and v.get("stato") == "abrogato":
                nuova = {
                    "stato": "abrogato",
                    "data_abrogazione": v.get("data_abrogazione"),
                    "abrogato_da": v.get("abrogato_da"),
                    "ereditata_da": cid(n["id"]),
                }
            giu(n.get("figli"), cid(n["id"]), nuova)

    giu(doc.get("partizioni"), canon, None)
    giu(doc.get("allegati"), canon, None)
    return out


RX_TRATTINI = re.compile(r"-{6,}")
RX_AVVISO = re.compile(r"\b(?:ABROGAT[OAIE]|SOPPRESS[OAIE]|ABROGAZIONE)\b")
RX_MINUSC = re.compile(r"[a-z]")
TAG_NOTA = {"authorialNote", "note", "remark", "footnote"}
MESI_IT = {
    m: i + 1
    for i, m in enumerate(
        "GENNAIO FEBBRAIO MARZO APRILE MAGGIO GIUGNO LUGLIO AGOSTO SETTEMBRE OTTOBRE NOVEMBRE DICEMBRE".split()
    )
}
_RM = "|".join(MESI_IT)
RX_CONVERSIONE = re.compile(
    r"(?:ABROGAT[OAIE]|SOPPRESS[OAIE])\s+(?:DAL(?:L['’]\s*)?|DALLA|DA)\s+"
    r"(?P<tipo>(?:REGIO\s+)?(?:R\.\s*)?D\.\s*L\.?(?:\s*(?:LUOGOTENENZIALE|LGT\.?))?|(?:REGIO\s+)?DECRETO[\s-]+LEGGE(?:\s"
    r"+LUOGOTENENZIALE)?)"
    r"\s*(?P<g>\d{1,2})\s*[°º]?\s+(?P<m>" + _RM + r")\s*(?P<a>\d{4})?\s*,?\s*N\.\s*(?P<n>\d+)\s*[,.]?\s*(?:E\s+)?"
    r"CONVERTIT[OA]\b[^()]{0,80}?\bDALLA\s+(?:L\.|LEGGE)\s*(?P<lg>\d{1,2})\s*[°º]?\s+(?P<lm>"
    + _RM
    + r")\s+(?P<la>\d{4})\s*,?\s*N\.\s*(?P<ln>\d+)",
    re.I,
)


def sottotipo_decreto_legge(t):
    t = " ".join((t or "").upper().split())
    if "LUOGOTENENZIALE" in t or "LGT" in t:
        return "DECRETO-LEGGE LUOGOTENENZIALE"
    if t.startswith("REGIO") or t.startswith("R."):
        return "REGIO DECRETO-LEGGE"
    return "DECRETO-LEGGE"


def avvisi_conversione(x):
    t = " ".join(re.sub(r"<[^>]*>", " ", x.decode("utf-8", "replace") if isinstance(x, bytes) else x).split())
    out, visti = [], set()
    for m in RX_CONVERSIONE.finditer(t):
        legge = "legge-%s-%s" % (m.group("la"), m.group("ln"))
        k = (legge, m.group("tipo").upper(), m.group("g"), m.group("m").upper(), m.group("a"), m.group("n"))
        if k in visti:
            continue
        visti.add(k)
        out.append(
            {
                "legge": legge,
                "sottotipo": sottotipo_decreto_legge(m.group("tipo")),
                "tipo_scritto": " ".join(m.group("tipo").split()),
                "giorno": int(m.group("g")),
                "mese": MESI_IT[m.group("m").upper()],
                "anno": int(m.group("a")) if m.group("a") else None,
                "numero": m.group("n"),
                "testo": m.group(0)[:300],
            }
        )
    return out


def conversione_di(versione, abrogante):
    if not abrogante:
        return None
    return next((c for c in versione.get("avvisi_conversione") or [] if c["legge"] == abrogante), None)


def origine_ref(sezione, nota, prima, intero, forma):
    if sezione == "preamble":
        return "preambolo"
    if nota or RX_TRATTINI.search(prima or ""):
        return "nota"
    if intero and RX_AVVISO.search(intero) and not RX_MINUSC.search(forma or ""):
        return "avviso_abrogazione"
    return "testo"


RX_SEZIONE_ANNESSO = re.compile(r"^(?P<sez>.*?)\s*-\s*art\.\s*\S")


def sezione_annesso(nome):
    n = " ".join((nome or "").split())
    m = RX_SEZIONE_ANNESSO.match(n)
    return m.group("sez").strip() if m and m.group("sez").strip() else n


def id_annesso(canon, nome):
    slug = re.sub(r"[^0-9a-z]+", "-", sezione_annesso(nome).lower()).strip("-") or "senza-nome"
    return "%s/annesso-%s" % (canon, slug)


RX_ATTACHMENT_SCARTATO = re.compile(r"attachment «([^»]*)»")


def attachment_non_letti(inter):
    out = []
    for s_ in ((inter or {}).get("_interno") or {}).get("scartato") or []:
        if s_.get("motivo") != "attachment_non_letto":
            continue
        m = RX_ATTACHMENT_SCARTATO.search(str(s_.get("dove") or "")) or RX_ATTACHMENT_SCARTATO.search(
            " ".join(str(v) for v in s_.values())
        )
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out


def _ref_e_ins(xml_bytes, prov, pre, canon, non_letti=None):
    non_letti = set(non_letti or ())
    inv = {}
    for pid, p in (prov or {}).items():
        if not isinstance(p, dict):
            continue
        if p.get("eId"):
            inv.setdefault(("eId", p["eId"]), pid)
        elif p.get("nome") and len(p) == 1:
            inv.setdefault(("nome", p["nome"]), pid)
        elif p.get("elemento") == "preamble" and len(p) == 1:
            inv.setdefault(("elemento", "preamble"), pid)

    def cid(x):
        return canon + x[len(pre) :] if x.startswith(pre) else x

    refs, ins = [], {}
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return refs, ins, "xml non leggibile"

    def testo(el):
        return " ".join("".join(el.itertext()).split())

    def visita(el, cur, reg, sez, dove, nota, blocco, att=None):
        t = el.tag.split("}")[-1]
        k = (
            ("eId", el.get("eId"))
            if el.get("eId")
            else (("nome", el.get("name")) if t == "doc" and el.get("name") else None)
        )
        if k in inv:
            cur, reg = inv[k], True
        if t == "doc" and att is None and not reg and "attachment" in dove and el.get("name") in non_letti:
            att = el.get("name")
        if t in TAG_NOTA:
            nota = True
        if t == "attachment":
            dove = dove | {"attachment"}
        elif t == "table":
            dove = dove | {"tabella"}
        if t == "p":
            blocco = {"prima": [], "intero": testo(el)}
        if t == "ref" and el.get("href"):
            forma = testo(el)[:160]
            o = origine_ref(
                sez, nota, "".join(blocco["prima"]) if blocco else "", blocco["intero"] if blocco else "", forma
            )
            if reg:
                motivo = None
            elif sez == "preamble":
                motivo = "preambolo_non_letto"
            elif "attachment" in dove:
                motivo = "attachment_non_letto"
            elif nota:
                motivo = "nota_autore"
            elif "tabella" in dove:
                motivo = "tabella"
            else:
                motivo = "corpo_senza_partizione"
            if motivo == "attachment_non_letto" and att is not None:
                refs.append((id_annesso(canon, att), el.get("href"), forma, "parte_non_letta", motivo, o))
            else:
                refs.append((cid(cur), el.get("href"), forma, o, motivo))
        elif t == "ins" and el.get("eId") and sez != "preamble":
            ins[el.get("eId")] = [
                id_annesso(canon, att) if (att is not None and not reg) else cid(cur),
                testo(el)[:300],
            ]
        if blocco is not None and el.text:
            blocco["prima"].append(el.text)
        sep = False
        for f in el:
            visita(f, cur, reg, sez, dove, nota or sep, blocco, att)
            if RX_TRATTINI.fullmatch(testo(f) or "x"):
                sep = True
            if blocco is not None and f.tail:
                blocco["prima"].append(f.tail)

    doc0 = root[0] if len(root) else root
    for b in doc0:
        if b.tag.split("}")[-1] == "preamble":
            pp = inv.get(("elemento", "preamble"))
            visita(b, pp or pre, bool(pp), "preamble", frozenset(), False, None)
    for b in root.iter():
        t = b.tag.split("}")[-1]
        if t in ("body", "attachments"):
            visita(b, pre, False, t, frozenset(), False, None)
    return refs, ins, None


RX_DATA_ESPRESSIONE = re.compile(
    rb"<(?:\w+:)?FRBRExpression\b.*?<(?:\w+:)?FRBRdate\b[^>]*?\bdate=\"(\d{4}-\d{2}-\d{2})\"", re.S
)


def data_espressione_xml(x):
    fine = min([k for k in (x.find(b"<body"), x.find(b"<attachments"), x.find(b"</meta>")) if k >= 0] or [len(x)])
    m = RX_DATA_ESPRESSIONE.search(x, 0, fine + 7)
    return m.group(1).decode() if m else None


def avvisi_grezzo(x):
    t = re.sub(r"<[^>]*>", " ", x.decode("utf-8", "replace") if isinstance(x, bytes) else x)
    return len(RX_AVVISO.findall(t))


def _annesso_senza_regola(doc, aa, parts, idd, canon):
    import copy

    pri = {k: v["vigenza_prima"] for k, v in aa.items() if isinstance(v, dict) and "vigenza_prima" in v}
    if not pri:
        return {}
    d2 = copy.deepcopy(doc)

    def trova(lst, k):
        for n in lst or []:
            if n.get("id") == k:
                return n
            r = trova(n.get("figli"), k)
            if r is not None:
                return r
        return None

    for k, vp in pri.items():
        n = trova(d2.get("partizioni"), k) or trova(d2.get("allegati"), k)
        if n is None:
            continue
        if vp is None:
            n.pop("vigenza", None)
        else:
            n["vigenza"] = vp
    p0 = _partizioni(d2, canon)
    out = {}
    for k in pri:
        ck = canon + k[len(idd) :] if k.startswith(idd) else k
        for pid, voce in parts.items():
            if (pid == ck or pid.startswith(ck + "/")) and p0.get(pid) != voce:
                out.setdefault(ck, {})[pid] = p0.get(pid)
    return out


def _testo_allegati(annessi, vv, canon, ctx):
    from ricerca_normattiva import allegati_testo as AT

    ultima = {}
    for x in vv:
        if x.get("manca"):
            continue
        for nome in x.get("attachment_non_letti") or []:
            ultima[id_annesso(canon, nome)] = x
    per_versione = {}
    for aid, A_ in annessi.items():
        x = ultima.get(aid)
        if x is None:
            A_.update(
                con_testo=False,
                testo=None,
                classe_testo="non_trovato",
                tipo_testo="",
                n_parole=0,
                versione_testo=None,
                n_attachment_letti=0,
                motivo_senza_testo="non_trovato",
            )
            continue
        j = x["j"]
        if j not in per_versione:
            L, cod, v = ctx["L"], ctx["codice"], ctx["ver"][j]
            with open("%s/akn/%s_%s.xml" % (L, cod, v["R"]), "rb") as f:
                per_versione[j] = AT.testi_nodi(f.read(), lambda n: id_annesso(canon, n))
        e = per_versione[j].get(aid) or {
            "classe": "non_trovato",
            "tipo": "",
            "parole": 0,
            "testo": "",
            "n_attachment": 0,
            "con_testo": False,
            "motivo_senza_testo": "non_trovato",
        }
        A_.update(
            con_testo=bool(e["con_testo"]),
            testo=e["testo"] if e["con_testo"] else None,
            classe_testo=e["classe"],
            tipo_testo=e["tipo"],
            n_parole=e["parole"],
            versione_testo=x["V"],
            n_attachment_letti=e["n_attachment"],
            motivo_senza_testo=e["motivo_senza_testo"],
        )


def articoli_nel_corpo(xml_bytes) -> int:
    from lxml import etree

    loc = lambda el: etree.QName(el).localname if isinstance(el.tag, str) else ""
    root = etree.fromstring(xml_bytes, etree.XMLParser(huge_tree=True))
    n = 0
    for body in (b for b in root.iter() if loc(b) == "body"):
        pila = [body]
        while pila:
            el = pila.pop()
            for c in el:
                if isinstance(c.tag, str) and loc(c) not in ("quotedStructure", "quotedText"):
                    if loc(c) == "article":
                        n += 1
                    pila.append(c)
    return n


def raccogli_versione(ctx, j, out):
    L, idd, cod, v = ctx["L"], ctx["id"], ctx["codice"], ctx["ver"][j]
    canon = canonico_del_contesto(ctx)
    rec = {
        "j": j,
        "V": v["V"],
        "inizio": iso(v.get("inizio")),
        "R": iso(v["R"]),
        "espressione": iso(v.get("espressione")),
    }
    try:
        doc = json.load(open("%s/%s.json" % (out, idd), encoding="utf-8"))
        inter = json.load(open("%s_interno/%s.json" % (out, idd), encoding="utf-8"))
    except Exception as ex:
        rec["manca"] = "uscita del parser assente: %s" % type(ex).__name__
        doc = inter = None
    if doc is not None:
        rec["partizioni"] = _partizioni(doc, canon)
        rec["vigenza_atto"] = doc.get("vigenza")
        if (inter.get("_interno") or {}).get("allegati_solo_intestazione"):
            rec["allegati_solo_intestazione"] = inter["_interno"]["allegati_solo_intestazione"]
        aa = (inter.get("_interno") or {}).get("articoli_annesso_abrogati")
        if aa:
            rec["articoli_annesso_abrogati"] = sorted(canon + k[len(idd) :] if k.startswith(idd) else k for k in aa)
            sg_i = (inter.get("_interno") or {}).get("annessi_segnali")
            if sg_i is not None:
                rec["annessi_segnali"] = {
                    (canon + k[len(idd) :] if k.startswith(idd) else k): dict(v, da_segnaposto=True)
                    for k, v in sg_i.items()
                }
            else:
                rec["annessi_segnali"] = {
                    (canon + k[len(idd) :] if k.startswith(idd) else k): {
                        "abrogato_da": v.get("abrogato_da"),
                        "come_modificato": bool(v.get("come_modificato")),
                        "serie_romana": bool(v.get("serie_romana")),
                    }
                    for k, v in aa.items()
                    if isinstance(v, dict)
                }
            rec["annesso_senza_regola"] = _annesso_senza_regola(doc, aa, rec["partizioni"], idd, canon)
        rec["data_espressione"] = (doc.get("sorgente") or {}).get("data_espressione")
        x = open("%s/akn/%s_%s.xml" % (L, cod, v["R"]), "rb").read()
        nl = attachment_non_letti(inter)
        if nl:
            rec["attachment_non_letti"] = nl
        ac = avvisi_conversione(x)
        if ac:
            rec["avvisi_conversione"] = ac
        rec["ref"], rec["ins"], err = _ref_e_ins(x, (inter.get("_interno") or {}).get("provenienza"), idd, canon, nl)
        if err:
            rec["errore_xml"] = err
    else:
        try:
            grezzo = open("%s/akn/%s_%s.xml" % (L, cod, v["R"]), "rb").read()
            de = data_espressione_xml(grezzo)
            rec["grezzo_avvisi_abrogazione"] = avvisi_grezzo(grezzo)
        except OSError:
            de = None
        if de:
            rec["data_espressione"] = de
            rec["data_espressione_da"] = "akn_senza_uscita"
    if not rec.get("partizioni"):
        try:
            rec["articoli_corpo_akn"] = articoli_nel_corpo(open("%s/akn/%s_%s.xml" % (L, cod, v["R"]), "rb").read())
        except OSError:
            rec["articoli_corpo_akn"] = None
    os.makedirs(L + "/stor", exist_ok=True)
    with gzip.open("%s/stor/V%d.json.gz" % (L, j), "wt", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False)


def metadati_akn(xml_bytes):
    root = ET.fromstring(xml_bytes)
    refs = {}
    for el in root.iter():
        t = el.tag.split("}")[-1]
        if t in ("passiveRef", "activeRef", "original") and el.get("eId"):
            refs[el.get("eId")] = el.get("href")
    eventi = []
    for el in root.iter():
        if el.tag.split("}")[-1] == "eventRef":
            h = refs.get(el.get("source") or "")
            a = atto_da_href(h) if h else None
            ev = {
                "data": el.get("date"),
                "fonte": el.get("source"),
                "href": h,
                "atto": a[0] if a else None,
                "originale": (el.get("source") or "").startswith("ro"),
            }
            if ev["data"] and ev["data"] < DATA_MINIMA:
                ev.update(data=None, data_fonte=el.get("date"), flag=["data_fonte_non_plausibile"])
            eventi.append(ev)
    mods = {"passive": [], "active": []}
    for el in root.iter():
        t = el.tag.split("}")[-1]
        if t not in ("passiveModifications", "activeModifications"):
            continue
        k = "passive" if t.startswith("passive") else "active"
        for tm in el:
            if tm.tag.split("}")[-1] != "textualMod":
                continue
            s = next((x.get("href") for x in tm if x.tag.endswith("}source")), None)
            d = next((x.get("href") for x in tm if x.tag.endswith("}destination")), None)
            testo = " ".join(
                " ".join(x.itertext()) for x in tm if x.tag.endswith("}new") or x.tag.endswith("}old")
            ).split()
            mods[k].append({"tipo": tm.get("type"), "source": s, "destination": d, "testo": " ".join(testo)[:400]})
    return eventi, mods


RX_DISPOSTO = re.compile(
    r"\b(?:ha disposto|ha abrogato|ha modificato)\b.{0,120}?\b(la modifica|l'abrogazione|l'introduzione|"
    r"la sostituzione|la soppressione|l'inserimento|la proroga|la sospensione|il differimento|la decorrenza|"
    r"l'efficacia|l'interpretazione autentica|la rettifica|la deroga)",
    re.I,
)


def tipo_novella(testo, tipo_mod):
    m = RX_DISPOSTO.search(testo or "")
    return {"textualMod": tipo_mod, "disposto": m.group(1).lower() if m else None}


def _testo_proprio(p):
    return [p[3], p[4], p[5]]


def _stato(vig):
    v = vig or {}
    return v.get("stato") or "vigente"


def vigenza_ricavata(vv):
    lette = [i for i, x in enumerate(vv) if not x.get("manca")]
    if not lette:
        return None
    k = lette[-1]
    if (vv[k].get("vigenza_atto") or {}).get("stato") != "abrogato":
        return None
    i = k
    while i > 0 and not vv[i - 1].get("manca") and (vv[i - 1].get("vigenza_atto") or {}).get("stato") == "abrogato":
        i -= 1
    vp = vv[i].get("vigenza_atto") or {}
    d = vp.get("data_abrogazione")
    if i == 0:
        regola = "parser_prima_versione_abrogata" if d else "non_ricavabile_abrogato_dalla_prima_versione"
    elif vv[i - 1].get("manca"):
        if d:
            regola = "parser_prima_versione_abrogata"
        elif vv[i - 1].get("grezzo_avvisi_abrogazione") == 0 and vv[i].get("inizio"):
            d = vv[i]["inizio"]
            regola = "inizio_prima_versione_con_avviso_dopo_non_letta_senza_avvisi"
        else:
            regola = "non_ricavabile_dopo_versione_non_letta"
    elif d and d > (vv[i - 1].get("inizio") or ""):
        regola = "parser_prima_versione_abrogata"
    else:
        d = vv[i].get("inizio")
        regola = "inizio_prima_versione_con_avviso"
    succ, cur = [], vp.get("abrogato_da")
    for x in vv[i + 1 : k + 1]:
        if x.get("manca"):
            continue
        a = (x.get("vigenza_atto") or {}).get("abrogato_da")
        if a and a != cur:
            succ.append(
                {
                    "dal": x.get("inizio"),
                    "abrogato_da": a,
                    "data_parser": (x.get("vigenza_atto") or {}).get("data_abrogazione"),
                }
            )
            dc = conversione_di(x, a)
            if dc:
                succ[-1]["decreto_convertito"] = dc
            cur = a
    out = {
        "data_abrogazione_ricavata": d,
        "abrogato_da_ricavato": vp.get("abrogato_da"),
        "regola_data_ricavata": regola,
        "versione_ricavata": vv[i].get("V"),
        "abrogazioni_successive": succ,
        "allegati_solo_intestazione": vv[i].get("allegati_solo_intestazione") or [],
    }
    dc = conversione_di(vv[i], vp.get("abrogato_da"))
    if dc:
        out["decreto_convertito"] = dc
    return out


def storicizza_atto(res, ctx):
    L, D = ctx["L"], ctx["D"]
    canon = canonico_del_contesto(ctx)
    vv = []
    for j in range(len(ctx["ver"])):
        p = "%s/stor/V%d.json.gz" % (L, j)
        if os.path.exists(p):
            with gzip.open(p, "rt", encoding="utf-8") as f:
                vv.append(json.load(f))
        else:
            vv.append(
                {
                    "j": j,
                    "V": ctx["ver"][j]["V"],
                    "manca": "riassunto della versione assente (tempo limite o errore)",
                    "inizio": iso(ctx["ver"][j].get("inizio")),
                    "R": iso(ctx["ver"][j]["R"]),
                    "espressione": iso(ctx["ver"][j].get("espressione")),
                }
            )
    rossi, anomalie = [], []
    for x in vv:
        if x.get("manca"):
            rossi.append("V%s: %s" % (x["V"], x["manca"]))
    for x in vv:
        if not x.get("inizio"):
            de = iso(x.get("data_espressione"))
            x["inizio"] = de or x.get("espressione")
            x["inizio_tipo"] = "entrata_in_vigore" if de else "gazzetta"
        if x.get("inizio") and x["inizio"] < DATA_MINIMA:
            gu = iso(ctx.get("gu"))
            x["inizio_fonte"] = x["inizio"]
            if gu and gu >= DATA_MINIMA:
                x["inizio"] = gu
                x["inizio_tipo"] = "gazzetta_per_data_non_plausibile"
            else:
                x["inizio_tipo"] = "data_fonte_non_plausibile"
    ultimo_R = vv[-1]["R"]
    part = collections.OrderedDict()
    aperti = {}

    def chiudi(pid, fine):
        iv = aperti.pop(pid)
        iv["al"] = fine
        part[pid]["intervalli"].append(iv)

    prima_inizio = vv[0]["inizio"]
    non_lette, letta_prima = [], False
    viva = None
    for x in reversed(vv):
        if x.get("manca"):
            continue
        s_ = set(x.get("articoli_annesso_abrogati") or ())
        viva = s_ if viva is None else (viva & s_)
        for pid in s_ - viva:
            for apid, voci in (x.get("annesso_senza_regola") or {}).items():
                if apid == pid:
                    for q, voce in voci.items():
                        if voce is not None:
                            x["partizioni"][q] = voce
        x["articoli_annesso_abrogati"] = sorted(viva)
    annessi_dettaglio = {}
    for x in vv:
        if x.get("manca"):
            continue
        for pid_ in x.get("articoli_annesso_abrogati") or ():
            if pid_ not in annessi_dettaglio:
                sg = (x.get("annessi_segnali") or {}).get(pid_) or {}
                annessi_dettaglio[pid_] = {
                    "V": x["V"],
                    "dal": x["inizio"],
                    "abrogato_da": sg.get("abrogato_da"),
                    "come_modificato": bool(sg.get("come_modificato")),
                    "serie_romana": bool(sg.get("serie_romana")),
                    "da_segnaposto": bool(sg.get("da_segnaposto")),
                }
    for x in vv:
        if x.get("manca"):
            for pid in aperti:
                aperti[pid].setdefault("buchi", []).append(x["V"])
            non_lette.append(x)
            continue
        ini = x["inizio"]
        presenti = x["partizioni"]
        annesso_abr = set(x.get("articoli_annesso_abrogati") or ())
        for pid, p in presenti.items():
            if pid not in part:
                part[pid] = {"tipo": p[0], "num": p[1], "etichetta": p[2], "padre": p[7], "intervalli": []}
            st = _stato(p[6])
            testo = _testo_proprio(p)
            imp = _impronta(testo)
            dab = (p[6] or {}).get("data_abrogazione")
            chiave = (imp, st, dab, (p[6] or {}).get("abrogato_da"))
            iv = aperti.get(pid)
            if iv is not None and iv["_chiave"] == chiave:
                iv["versioni"].append(x["V"])
                continue
            inizio = ini
            flag = []
            sostituite, buchi = None, None
            if iv is not None:
                prec_vig, prec_imp = iv["stato"] == "vigente", iv["impronta"]
                if st == "abrogato" and dab:
                    if prec_vig and prec_imp != imp:
                        if (p[6] or {}).get("ereditata_da") in annesso_abr:
                            flag.append("modificato")
                        else:
                            anomalie.append(
                                {
                                    "partizione": pid,
                                    "regola": "D1",
                                    "cosa": "testo dell'abrogata diverso dall'ultimo vigente",
                                    "versione": x["V"],
                                }
                            )
                    if dab > iv["dal"] and dab != ini:
                        inizio = dab
                    flag.append("abrogato_ereditato" if (p[6] or {}).get("ereditata_da") else "abrogato")
                elif prec_imp != imp:
                    flag.append("modificato")
                else:
                    flag.append("stato_cambiato")
                if inizio == iv["dal"]:
                    vecchio = aperti.pop(pid)
                    sostituite = vecchio.get("sostituite_stesso_giorno", []) + [
                        {
                            "versioni": vecchio["versioni"],
                            "impronta": vecchio["impronta"],
                            "stato": vecchio["stato"],
                            "flag": vecchio["flag"],
                        }
                    ]
                    flag = (
                        [f for f in vecchio["flag"] if f in ("inserito", "dopo_non_letto")]
                        + flag
                        + ["stessa_data_di_inizio"]
                    )
                    buchi = vecchio.get("buchi")
                else:
                    chiudi(pid, giorno_prima(inizio) if inizio > iv["dal"] else iv["dal"])
            elif non_lette:
                dal_nl = non_lette[0]["inizio"] or non_lette[0].get("espressione")
                part[pid]["intervalli"].append(
                    {
                        "dal": dal_nl,
                        "al": giorno_prima(ini) if dal_nl and ini > dal_nl else dal_nl,
                        "stato": "non_letto",
                        "flag": ["non_letto"],
                        "impronta": None,
                        "testo": [None, None, None],
                        "vigenza_parser": None,
                        "versioni": [y["V"] for y in non_lette],
                    }
                )
                flag.append("dopo_non_letto")
                if letta_prima:
                    flag.append("inserito")
                if st == "abrogato":
                    flag.append("abrogato_ereditato" if (p[6] or {}).get("ereditata_da") else "abrogato")
            else:
                if ini != prima_inizio:
                    flag.append("inserito")
                if st == "abrogato":
                    flag.append("abrogato_ereditato" if (p[6] or {}).get("ereditata_da") else "abrogato")
                    if dab and dab < ini and pid not in annesso_abr:
                        anomalie.append(
                            {
                                "partizione": pid,
                                "regola": "D1",
                                "versione": x["V"],
                                "cosa": "abrogata alla prima comparsa, data di abrogazione %s prima della versione"
                                % dab,
                            }
                        )
            ps = [m for m in ((p[6] or {}).get("modifiche") or []) if m.get("tipo")]
            if ps:
                flag.append("parte_soppressa")
            if st == "abrogato" and pid in annesso_abr:
                flag.append("abrogato_annesso")
            aperti[pid] = {
                "dal": inizio,
                "al": None,
                "stato": st,
                "flag": flag,
                "impronta": imp,
                "testo": testo,
                "vigenza_parser": p[6],
                "versioni": [x["V"]],
                "_chiave": chiave,
            }
            if sostituite:
                aperti[pid]["sostituite_stesso_giorno"] = sostituite
            if buchi:
                aperti[pid]["buchi"] = buchi
        for pid in [k for k in aperti if k not in presenti]:
            iv = aperti[pid]
            if ini == iv["dal"]:
                aperti.pop(pid)
                sost = {
                    "versioni": iv["versioni"],
                    "impronta": iv["impronta"],
                    "stato": iv["stato"],
                    "flag": iv["flag"],
                }
                if part[pid]["intervalli"]:
                    part[pid]["intervalli"][-1].setdefault("sostituite_stesso_giorno", []).append(sost)
                else:
                    iv["al"] = iv["dal"]
                    iv["flag"] = iv["flag"] + ["solo_in_versione_sostituita_stesso_giorno"]
                    iv.setdefault("flag_fine", []).append("sparita")
                    part[pid]["intervalli"].append(iv)
                continue
            iv.setdefault("flag_fine", []).append("sparita")
            chiudi(pid, giorno_prima(ini) if ini > iv["dal"] else iv["dal"])
        non_lette, letta_prima = [], True
    for pid in list(aperti):
        chiudi(pid, None)
    annessi_abrogati = [
        pid for pid, P in part.items() if any("abrogato_annesso" in iv["flag"] for iv in P["intervalli"])
    ]
    vig_ult = next((x.get("vigenza_atto") for x in reversed(vv) if not x.get("manca")), None) or {}
    atto_iv = [{"dal": prima_inizio, "al": None, "stato": "vigente"}]
    dab_atto = vig_ult.get("data_abrogazione") if vig_ult.get("stato") == "abrogato" else None
    ricavata = vigenza_ricavata(vv)
    flag_d3 = ["abrogato_con_l_atto_D3"]
    if vig_ult.get("stato") == "abrogato" and not dab_atto and ricavata and ricavata["data_abrogazione_ricavata"]:
        dab_atto = ricavata["data_abrogazione_ricavata"]
        flag_d3 = ["abrogato_con_l_atto_D3", "data_atto_ricavata"]
    if vig_ult.get("stato") == "abrogato":
        if dab_atto:
            atto_iv = [
                {"dal": prima_inizio, "al": giorno_prima(dab_atto), "stato": "vigente"},
                {"dal": dab_atto, "al": None, "stato": "abrogato", "abrogato_da": vig_ult.get("abrogato_da")},
            ]
            for pid, P in part.items():
                u = P["intervalli"][-1]
                if u["stato"] == "vigente" and u["al"] is None:
                    if u["dal"] < dab_atto:
                        u["al"] = giorno_prima(dab_atto)
                        P["intervalli"].append(
                            dict(u, dal=dab_atto, al=None, stato="abrogato", flag=list(flag_d3), versioni=[])
                        )
                    else:
                        u["stato"] = "abrogato"
                        u["flag"] = u["flag"] + flag_d3
        else:
            atto_iv = [
                {
                    "dal": prima_inizio,
                    "al": None,
                    "stato": "abrogato",
                    "data_abrogazione": None,
                    "nota": "data di abrogazione NON DISPONIBILE (dichiarata dal parser)",
                }
            ]
    for pid, P in part.items():
        prec = None
        for iv in P["intervalli"]:
            iv.pop("_chiave", None)
            if iv["al"] is not None and iv["al"] < iv["dal"]:
                anomalie.append(
                    {
                        "partizione": pid,
                        "regola": "intervallo",
                        "cosa": "fine %s prima dell'inizio %s" % (iv["al"], iv["dal"]),
                    }
                )
            if prec is not None and prec["al"] is not None and prec["al"] >= iv["dal"]:
                anomalie.append(
                    {
                        "partizione": pid,
                        "regola": "intervallo",
                        "cosa": "intervalli sovrapposti %s/%s" % (prec["al"], iv["dal"]),
                    }
                )
            if iv.get("buchi"):
                anomalie.append({"partizione": pid, "regola": "buco", "cosa": "versioni senza uscita %s" % iv["buchi"]})
            prec = iv
    cod = ctx["codice"]
    ult = ctx["ver"][-1]
    try:
        eventi, mods = metadati_akn(open("%s/akn/%s_%s.xml" % (L, cod, ult["R"]), "rb").read())
    except Exception as ex:
        eventi, mods = [], {"passive": [], "active": []}
        anomalie.append(
            {"regola": "metadati", "cosa": "AKN dell'ultima versione non leggibile: %s" % type(ex).__name__}
        )
    per_data = collections.defaultdict(list)
    for e in eventi:
        if not e["originale"] and e["atto"] and e["data"]:
            per_data[e["data"]].append(e["atto"])
    prima_ins = {}
    for x in vv:
        for eid, (pid, testo) in (x.get("ins") or {}).items():
            s_ = prima_ins.get(eid)
            if s_ is None or s_["testo"] != testo:
                prima_ins[eid] = {"versione": x["V"], "dal": x["inizio"], "partizione": pid, "testo": testo}
    date_ev = sorted(per_data)

    def modificanti(dal):
        if not dal:
            return [], None
        if dal in per_data:
            return sorted(set(per_data[dal])), "stessa_data"
        prima = [d for d in date_ev if d <= dal]
        return (sorted(set(per_data[prima[-1]])), "evento_precedente_%s" % prima[-1]) if prima else ([], None)

    passive = []
    for m in mods["passive"]:
        eid = (m["destination"] or "").lstrip("#")
        pi = prima_ins.get(eid)
        r = {
            "tipo": tipo_novella(m["testo"], m["tipo"]),
            "destinazione": m["destination"],
            "testo": m["testo"],
            "partizione": pi["partizione"] if pi else None,
            "dal": pi["dal"] if pi else None,
            "atti_modificanti": modificanti(pi["dal"])[0] if pi else [],
            "metodo_atti": modificanti(pi["dal"])[1] if pi else None,
            "fonte_dichiarata": None if (m["source"] or "#") == "#" else m["source"],
        }
        if r["fonte_dichiarata"]:
            a = atto_da_href(r["fonte_dichiarata"])
            r["atto_fonte"] = a[0] if a else None
        passive.append(r)
    active = []
    for m in mods["active"]:
        s, d = atto_da_href(m["source"] or ""), atto_da_href(m["destination"] or "")
        active.append(
            {
                "tipo": tipo_novella(m["testo"], m["tipo"]),
                "da": canon if s else None,
                "da_frammento": s[1] if s else m["source"],
                "atto_modificato": d[0] if d else None,
                "frammento_modificato": d[1] if d else m["destination"],
                "testo": m["testo"],
            }
        )
    cit = collections.OrderedDict()
    for x in vv:
        if x.get("manca"):
            continue
        for r in x.get("ref") or []:
            pid, h, forma = r[0], r[1], r[2]
            o = r[3] if len(r) > 3 else None
            mot = r[4] if len(r) > 4 else None
            ot = r[5] if len(r) > 5 else None
            a = atto_da_href(h)
            k = ((pid, a[0], a[1], o) if a else (pid, None, h, o)) + ((ot,) if len(r) > 5 else ())
            c = cit.get(k)
            if c is None:
                cit[k] = {
                    "partizione": pid,
                    "atto_citato": k[1],
                    "frammento": k[2],
                    "dal": x["inizio"],
                    "al": x["R"],
                    "forme": [forma] if forma else [],
                    "n_versioni": 1,
                }
                if len(r) > 3:
                    cit[k]["origine"] = o
                    cit[k]["motivo_da_atto"] = mot
                if len(r) > 5:
                    cit[k]["origine_testo"] = ot
            else:
                c["al"] = x["R"]
                c["n_versioni"] += 1
                if forma and forma not in c["forme"] and len(c["forme"]) < 3:
                    c["forme"].append(forma)
    for c in cit.values():
        if c["al"] == ultimo_R:
            c["al"] = None
    for P in part.values():
        for iv in P["intervalli"]:
            if iv["al"] == ultimo_R:
                iv["al"] = None
            if iv["dal"] and iv["dal"] > ultimo_R and "futuro" not in iv["flag"]:
                iv["flag"] = iv["flag"] + ["futuro"]
    annessi = collections.OrderedDict()
    for x in vv:
        if x.get("manca"):
            continue
        for nome in x.get("attachment_non_letti") or []:
            a_ = annessi.setdefault(
                id_annesso(canon, nome),
                {"sezione": sezione_annesso(nome), "attachment": [], "dal": x["inizio"], "al": x["R"], "versioni": []},
            )
            if " ".join(nome.split()) not in a_["attachment"] and len(a_["attachment"]) < 50:
                a_["attachment"].append(" ".join(nome.split()))
            if x["V"] not in a_["versioni"]:
                a_["versioni"].append(x["V"])
            a_["al"] = x["R"]
    for pid_ in [c["partizione"] for c in cit.values()] + [m["partizione"] for m in passive if m["partizione"]]:
        if pid_.startswith(canon + "/annesso-") and pid_ not in annessi:
            annessi[pid_] = {"sezione": None, "attachment": [], "dal": None, "al": None, "versioni": []}
    for a_ in annessi.values():
        a_["n_versioni"] = len(a_.pop("versioni"))
        if a_["al"] == ultimo_R:
            a_["al"] = None
    if annessi:
        _testo_allegati(annessi, vv, canon, ctx)
    flag = collections.Counter(f for P in part.values() for iv in P["intervalli"] for f in iv["flag"])
    flag.update("stato:" + iv["stato"] for P in part.values() for iv in P["intervalli"])
    flag.update("textualMod_passivo:%s" % m["tipo"]["textualMod"] for m in passive)
    flag.update("textualMod_attivo:%s" % m["tipo"]["textualMod"] for m in active)
    flag.update("disposto:%s" % m["tipo"]["disposto"] for m in active if m["tipo"]["disposto"])
    n_iv = sum(len(P["intervalli"]) for P in part.values())
    n_cit = len(cit)
    grafo = {
        "nodi": {"Atto": 1, "Partizione": len(part), "Intervallo": n_iv, "Evento": len(eventi)},
        "archi": {
            "CONTIENE": len(part),
            "HA_INTERVALLO": n_iv,
            "SEGUE": n_iv - sum(1 for P in part.values() if P["intervalli"]),
            "EVENTO": len(eventi),
            "MODIFICATO_DA": sum(len(set(v)) for v in per_data.values()),
            "NOVELLA": sum(1 for m in passive if m["partizione"]),
            "MODIFICA": len(active),
            "CITA_GREZZA": n_cit,
        },
    }
    grafo["nodi_tot"] = sum(grafo["nodi"].values())
    grafo["archi_tot"] = sum(grafo["archi"].values())
    st = {
        "schema": VERSIONE_SCHEMA,
        "atto": canon,
        "id_parser": ctx["id"],
        "codice": cod,
        "versioni": [
            {
                "V": x["V"],
                "dal": x["inizio"],
                "al": (None if x["R"] == ultimo_R else x["R"]),
                "uscita": not x.get("manca"),
            }
            for x in vv
        ],
        "osservato_fino_al": ultimo_R,
        "vigenza_atto": vig_ult,
        "vigenza_ricavata": ricavata,
        "intervalli_atto": atto_iv,
        "partizioni": part,
        "eventi": eventi,
        "novelle": passive,
        "modifiche_attive": active,
        "citazioni": list(cit.values()),
        "allegati_non_letti": annessi,
        "annessi_abrogati": annessi_abrogati,
        "annessi_dettaglio": {k: v for k, v in annessi_dettaglio.items() if k in set(annessi_abrogati)},
        "anomalie": anomalie,
        "rossi": rossi,
    }
    st["verde"] = not rossi and not anomalie and bool(part)
    if not part:
        st["articoli_corpo_akn"] = {str(x["V"]): x.get("articoli_corpo_akn") for x in vv}
    os.makedirs(D + "/storico", exist_ok=True)
    p = "%s/storico/%s.json.gz" % (D, os.path.basename(L))
    with gzip.open(p + ".tmp", "wt", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)
    res["storico"] = {
        "verde": st["verde"],
        "partizioni": len(part),
        "intervalli": n_iv,
        "eventi": len(eventi),
        "novelle": len(passive),
        "novelle_con_partizione": grafo["archi"]["NOVELLA"],
        "modifiche_attive": len(active),
        "citazioni_grezze": n_cit,
        "anomalie": collections.Counter(a["regola"] for a in anomalie),
        "rossi": rossi[:5],
        "flag": dict(flag),
        "grafo": grafo,
        "bytes": os.path.getsize(p),
        "atto": canon,
    }
    return st


def risolvi(storici, solo_atti=None):
    from grafo import citazioni as C

    tutti = list(storici)
    ids = set()
    atti = set()
    for s in tutti:
        atti.add(s["atto"])
        ids.update(s["partizioni"].keys())
    if solo_atti is not None:
        atti &= set(solo_atti)
    occ = []
    stati = collections.Counter()
    for s in tutti:
        for c in s["citazioni"]:
            if not c["atto_citato"]:
                stati["href_non_riconosciuto"] += 1
                continue
            rf = rf_da_frammento(c["atto_citato"], c["frammento"])
            dest, liv, stato, rif = C.risolvi(rf, ids, atti)
            stati[stato] += 1
            occ.append((c["partizione"], dest, liv, stato, rif, (c["forme"] or [None])[0], c["dal"], c["al"]))
    return occ, stati
