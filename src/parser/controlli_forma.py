"""Form checks on the produced JSON (annex layout, tables, headings) against the raw source."""

import importlib
import json
import re
import unicodedata

ROMANI = (
    "bis",
    "ter",
    "quater",
    "quinquies",
    "sexies",
    "septies",
    "octies",
    "novies",
    "decies",
    "undecies",
    "duodecies",
    "terdecies",
    "quaterdecies",
    "quinquiesdecies",
    "sexiesdecies",
    "septiesdecies",
)
PUNTI = ".;:,"


def _nodi(pub):
    out = []

    def w(n, padre):
        out.append((n, padre))
        for f in n.get("figli") or []:
            w(f, n)

    for x in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
        w(x, None)
    return out


def _breve(t, n=90):
    t = " ".join(str(t or "").split())
    return t if len(t) <= n else "…" + t[-(n - 1) :]


def _successive(num, tipo):
    num = str(num or "").strip().lower()
    m = re.match(r"^([a-z]{1,2}|\d+)(?:[-\s]?([a-z]+))?$", num)
    if not m:
        return []
    base, suf = m.group(1), m.group(2)
    out = []
    if base.isdigit():
        out.append(str(int(base) + 1))
    elif len(base) == 1 and base < "z":
        out.append(chr(ord(base) + 1))
    elif len(base) == 2 and base[0] == base[1] and base[0] < "z":
        out.append(chr(ord(base[0]) + 1) * 2)
    if suf in ROMANI:
        i = ROMANI.index(suf)
        if i + 1 < len(ROMANI):
            out.append(base + "-" + ROMANI[i + 1])
    elif suf is None:
        out.append(base + "-bis")
    return out


def _re_etichetta(et):
    parti = et.split("-")
    return r"\s*-?\s*".join(re.escape(p) for p in parti) + r"\s*\)"


_ET = r"[a-z0-9]+(?:[\s-]*(?:%s))?\)" % "|".join(ROMANI)
RE_APERTO = re.compile(
    r"\b(lettere|lettera|numeri|numero|commi|comma)\s+%s(?:\s*,\s*%s)*\s*(,|\b(e|ed|o)\b)\s*$" % (_ET, _ET), re.I
)
RE_TRONCO = re.compile(
    r"(?:\b(?:di cui |previst[oiae] |indicat[oiae] |richiamat[oiae] )?"
    r"(?:all'|all’|al|alla|alle|ai|agli|dell'|dell’|del|della|delle|dei|degli|dall'|dall’|dal|dalla|"
    r"nell'|nell’|nel|nella|sull'|sull’|sul|sulla)\s*)"
    r"\b(articol[oi]|art\.|comm[ai]|letter[ae]|numer[oi]|allegat[oi]|capo|titolo|paragraf[oi]|punt[oi])"
    r"\s*[.,;:]?\s*$",
    re.I,
)


def f1(atto, nodi):
    out = []
    for n, _p in nodi:
        if n.get("tipo") not in ("lettera", "numero") or not isinstance(n.get("testo"), str):
            continue
        t = n["testo"]
        for s in _successive(n.get("num"), n.get("tipo")):
            m = re.search(r"[;:]\s*(?:\(\()?\s*" + _re_etichetta(s), t, re.I)
            if m:
                out.append(
                    {
                        "atto": atto,
                        "id": n["id"],
                        "testo": _breve(t[max(0, m.start() - 40) : m.end() + 40]),
                        "motivo": "contiene, dopo «%s», l'etichetta successiva «%s)»" % (t[m.start()], s),
                        "forma": "etichetta_successiva",
                    }
                )
                break
        m = RE_APERTO.search(t.rstrip())
        if m:
            out.append(
                {
                    "atto": atto,
                    "id": n["id"],
                    "testo": _breve(t),
                    "motivo": "finisce con un rinvio aperto «%s»" % m.group(0).strip(),
                    "forma": "rinvio_aperto",
                }
            )
    return out


RE_INTRO_FINE = re.compile(
    r"\b(?:di cui|previst[oiae]|indicat[oiae]|richiamat[oiae]|citat[oiae]|menzionat[oiae]|"
    r"elencat[oiae]|riportat[oiae]|stabilit[oiae]|definit[oiae]|disciplinat[oiae]|ai sensi|"
    r"a norma|in base|conformemente|secondo quanto (?:previsto|disposto))\s*$",
    re.I,
)
RE_INTRO_INIZIO = re.compile(r"^(?:di cui|previst[oiae]|indicat[oiae]|richiamat[oiae])\b", re.I)
F2_NON_CONTATI = {}


def f2(atto, nodi):
    out = []
    nc = F2_NON_CONTATI.setdefault(atto, [])
    del nc[:]
    for n, _p in nodi:
        t = n.get("testo")
        if not isinstance(t, str) or not t.strip():
            continue
        tt = t.rstrip()
        m = RE_TRONCO.search(tt)
        if not m:
            continue
        intro = bool(RE_INTRO_INIZIO.match(m.group(0).strip()) or RE_INTRO_FINE.search(tt[: m.start()]))
        fine = tt[-1] if tt[-1] in ".,;:" else ""
        if fine == "." and m.group(1).lower() == "art." and not re.search(r"art\.\s*\.$", tt, re.I):
            fine = ""
        parole = len(re.findall(r"[^\W_]+", tt))
        escl = None
        if parole < 5 and not intro:
            escl = "(i) titolo: meno di 5 parole, rinvio non introdotto"
        elif fine == ":" and n.get("figli"):
            escl = "(ii) «:» che introduce l'elenco dei figli"
        elif fine == "." and not intro:
            escl = "(iii) rinvio generico a fine periodo, non introdotto"
        caso = {
            "atto": atto,
            "id": n["id"],
            "testo": _breve(t),
            "motivo": "finisce con «%s» senza numero o etichetta" % m.group(0).strip(),
        }
        if escl:
            nc.append(dict(caso, escluso=escl))
        else:
            out.append(caso)
    return out


RE_RIEMPI = re.compile(r"\.{3,}|[.…]*…[.…]*")
RE_SEGNAPOSTO = re.compile(r"\(\(\s*(?:\.\s*)+\)\)|\(\s*(?:\.\s*){2,}\)")


def _punt_fine(t):
    t = RE_RIEMPI.sub("", t)
    m = re.search(r"[^\W_][^\w]*$", t)
    if not m:
        return None
    return "".join(c for c in m.group(0)[1:] if c in PUNTI)


def f3(atto, pub, interno, fonti, completezza, esito_completezza=None):
    out, anomalie = [], []
    if completezza is None and esito_completezza is None:
        return out, [{"anomalia": "F3 non eseguito: manca il modulo di completezza"}]
    I = (interno or {}).get("_interno", interno or {})
    punt_ref = {e["id"]: e for e in (I.get("punteggiatura_fine_aggiunta") or []) if isinstance(e, dict) and e.get("id")}
    dichiarati = DICHIARATI.setdefault(atto, [])
    del dichiarati[:]
    es = (
        esito_completezza
        if (esito_completezza is not None and hasattr(esito_completezza, "_fonti"))
        else completezza.completezza_grezza(pub, interno, dict(fonti), dettaglio=True)
    )
    tipo = {}
    testi = {}
    allegati = F3_ALLEGATI.setdefault(atto, [])
    del allegati[:]
    in_allegati = _ids_allegati(pub)
    for n, _p in _nodi(pub):
        if isinstance(n.get("testo"), str) and n.get("testo").strip():
            testi[n["id"]] = n["testo"]
            tipo[n["id"]] = n.get("tipo")
    grezzo_fine = {}
    for fi, f in enumerate(es._fonti):
        u, g, b2a = f["u"], f["g"], f["b2a"]
        ultimo = {}
        for j in range(u.n):
            pos = str(u.posizione(j))
            if pos.endswith("#testo"):
                ultimo[pos[:-6]] = j
        for nid, j in ultimo.items():
            if nid not in testi:
                continue
            x = b2a[j]
            if x < 0:
                continue
            s, o = g.seg[x], g.off[x]
            raw = []
            ss = s
            testo_s = g.segmenti[ss][0][o + 1 :]
            fine = False
            while True:
                for c in testo_s:
                    if c.isalnum():
                        fine = True
                        break
                    raw.append(c)
                if fine or ss + 1 >= len(g.segmenti) or len(raw) > 200:
                    break
                ss += 1
                testo_s = g.segmenti[ss][0]
            raw_s = RE_RIEMPI.sub("", RE_SEGNAPOSTO.sub("", "".join(raw)))
            p_grezzo = "".join(c for c in raw_s if c in PUNTI)
            grezzo_fine[nid] = (p_grezzo, es["fonti"][fi]["fonte"], g.posizione(x), "".join(raw)[:30])
            p_pub = _punt_fine(testi[nid])
            if p_pub is None:
                continue
            if nid in punt_ref:
                continue
            if (p_pub[-1:] or "") != (p_grezzo[-1:] or ""):
                out.append(
                    {
                        "atto": atto,
                        "id": nid,
                        "testo": _breve(testi[nid], 70),
                        "forma": "diversa_dalla_fonte",
                        "motivo": "fine pubblicata «%s», fonte «%s»" % (p_pub or "nessuna", p_grezzo or "nessuna"),
                        "fonte": es["fonti"][fi]["fonte"],
                        "posizione_grezzo": g.posizione(x),
                        "grezzo_dopo": "".join(raw)[:30],
                    }
                )
    for nid, t in testi.items():
        if tipo.get(nid) not in ("comma", "lettera", "numero"):
            continue
        if nid in punt_ref:
            continue
        if _punt_fine(t) == "":
            gf = grezzo_fine.get(nid)
            (allegati if nid in in_allegati else out).append(
                {
                    "atto": atto,
                    "id": nid,
                    "testo": _breve(t, 70),
                    "forma": "senza_punteggiatura",
                    "motivo": "nessuna punteggiatura finale; fonte «%s»"
                    % ((gf[0] or "nessuna") if gf else "non allineata"),
                    "fonte_uguale": bool(gf) and gf[0] == "",
                    "fonte": gf[1] if gf else None,
                    "posizione_grezzo": gf[2] if gf else None,
                    "grezzo_dopo": gf[3] if gf else None,
                }
            )
    for nid, e in punt_ref.items():
        t = testi.get(nid)
        segno = str(e.get("segno") or "")
        gf = grezzo_fine.get(nid)
        ultimo_ok = isinstance(t, str) and bool(segno) and t.rstrip().endswith(segno)
        manca = gf is not None and (gf[0][-1:] or "") != segno
        dichiarati.append(
            {
                "atto": atto,
                "id": nid,
                "testo": _breve(t or "", 70),
                "segno": segno,
                "fonte_dichiarata": e.get("fonte"),
                "fonte_grezza": (gf[0] or "nessuna") if gf else "non allineata",
                "segno_ultimo_carattere": ultimo_ok,
                "manca_nella_fonte": manca,
                "esito": "verificata" if (ultimo_ok and manca) else "non verificata",
            }
        )
    return out, anomalie


RE_VOCE_ELENCO = re.compile(
    r"\s*(?:\(?[a-z]{1,2}(?:[\s-]*(?:bis|ter|quater))?[.)]\s|\(?[ivx]+\)\s|\(?\d+[.)]\s|"
    r"colonna\s+\d|[•\-–—*]\s)",
    re.I,
)
RE_CHIUSO = re.compile(r"[.;:!?,…][\"'”’»)\]\s]*$")


TIPI_UNITA_PUNTI = ("punto", "numero", "lettera", "trattino", "sezione", "parte", "capo")


def f4(atto, nodi, allegati=None):
    out = []
    for n, _p in nodi:
        figli = [f for f in (n.get("figli") or [])]
        coppie = [
            (a, b) for a, b in zip(figli, figli[1:]) if a.get("tipo") == "paragrafo" and b.get("tipo") == "paragrafo"
        ]
        if figli and figli[0].get("tipo") == "paragrafo" and isinstance(n.get("testo"), str) and n["testo"].strip():
            coppie.insert(0, (n, figli[0]))
        for a, b in coppie:
            ta, tb = a.get("testo"), b.get("testo")
            if not isinstance(ta, str) or not isinstance(tb, str) or not ta.strip() or not tb.strip():
                continue
            if RE_CHIUSO.search(ta.rstrip()):
                continue
            lettere_a = [c for c in ta if c.isalpha()]
            if lettere_a and all(c.isupper() for c in lettere_a):
                continue
            if RE_VOCE_ELENCO.match(tb):
                continue
            m = re.match(r"[\s\"'“«(]*([^\W\d_])", tb)
            if m and m.group(1).islower():
                out.append(
                    {
                        "atto": atto,
                        "id": a["id"],
                        "id_successivo": b["id"],
                        "testo": _breve(ta, 50) + " | " + _breve(tb[:50], 50),
                        "motivo": "il paragrafo finisce senza chiusura e il seguente comincia in minuscolo",
                        "dentro_novella": "/nov-" in a["id"],
                    }
                )
    return out


DICHIARATI = {}
F3_ALLEGATI = {}


def _ids_allegati(pub):
    ids = set()

    def w(n):
        ids.add(n.get("id"))
        for f in n.get("figli") or []:
            w(f)

    for x in pub.get("allegati") or []:
        w(x)
    return ids


def dichiarazioni(atto, interno):
    I = (interno or {}).get("_interno", interno or {})
    out = {}
    for e in I.get("note_fonte") or []:
        if isinstance(e, dict) and e.get("partizione"):
            out.setdefault("%s/%s" % (atto, e["partizione"]), []).append("note_fonte")
    for k in ("punteggiatura_fine_aggiunta", "rinvii_riuniti", "paragrafi_uniti"):
        for e in I.get(k) or []:
            if isinstance(e, dict) and e.get("id"):
                out.setdefault(e["id"], []).append(k)
    for e in I.get("voci_separate") or []:
        if isinstance(e, dict):
            for c in ("id", "nuova"):
                if e.get(c):
                    out.setdefault(e[c], []).append("voci_separate")
    lr = I.get("lacune_recuperate") or {}
    if isinstance(lr, dict):
        for k in lr:
            out.setdefault("%s/%s" % (atto, k), []).append("lacune_recuperate")
    for e in I.get("forma_della_fonte") or []:
        if isinstance(e, dict) and e.get("id"):
            out.setdefault(e["id"], []).append("forma_della_fonte")
    return out


def _forma_fonte_voci(interno):
    I = (interno or {}).get("_interno", interno or {})
    return [e for e in (I.get("forma_della_fonte") or []) if isinstance(e, dict)]


def forma_della_fonte(atto, pub, interno, casi, es):
    voci = _forma_fonte_voci(interno)
    if not voci:
        return []
    nodi = {n.get("id"): n for n, _p in _nodi(pub)}
    fonti_es = list(getattr(es, "_fonti", None) or [])
    out = []
    for e in voci:
        nid, ctl = e.get("id"), str(e.get("controllo") or "")
        n = nodi.get(nid)
        P = []
        v = {
            "atto": atto,
            "id": nid,
            "controllo": ctl,
            "prova": e.get("prova"),
            "testo": _breve((n or {}).get("testo") or "", 70),
        }
        if n is None:
            P.append("nodo assente nel pubblicato")
        liste = [ctl] + (["F3_allegati"] if ctl == "F3" else [])
        if ctl not in ("F1", "F2", "F3", "F4"):
            P.append("controllo sconosciuto %r" % ctl)
        elif not any(c.get("id") == nid or c.get("id_successivo") == nid for k in liste for c in casi.get(k) or []):
            P.append("nessun caso %s su questo id" % ctl)
        if n is not None:
            if not fonti_es:
                P.append("allineamento della completezza non disponibile")
            else:
                tot = allin = 0
                pezzi = []
                for f in fonti_es:
                    u, b2a = f["u"], f["b2a"]
                    ut = u.testo()
                    js = [j for j in range(u.n) if u.posizione(j) in (nid + "#etichetta", nid + "#testo")]
                    tot += len(js)
                    allin += sum(1 for j in js if b2a[j] >= 0)
                    pezzi.append("".join(ut[j] for j in js))
                norm = "".join(pezzi)
                v["caratteri"], v["allineati"] = tot, allin
                if not tot:
                    P.append("nessun carattere del nodo nell'uscita della completezza")
                elif allin == tot:
                    v["metodo"] = "allineamento"
                elif any(norm in f["g"].testo() for f in fonti_es):
                    v["metodo"] = "sottostringa del grezzo"
                else:
                    P.append("testo del nodo non nella fonte grezza (%d caratteri su %d allineati)" % (allin, tot))
        v["esito"] = "verificata" if not P else "non verificata"
        v["problemi"] = P
        out.append(v)
    return out


def _piatto(t):
    t = RE_APOSTROFO_ACCENTO.sub("", _senza_diacritici(t)).replace("’", "'")
    return "".join(t.split())


def _paragrafi_docx(path):
    import zipfile

    from lxml import etree

    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
    r = etree.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    out = []

    def testo(p):
        acc = []

        def w(e):
            if not isinstance(e.tag, str) or e.tag == MC + "Fallback":
                return
            if e.tag == W + "t":
                acc.append(e.text or "")
            for c in e:
                w(c)

        w(p)
        return "".join(acc)

    def w(e):
        if not isinstance(e.tag, str) or e.tag == MC + "Fallback":
            return
        if e.tag == W + "p":
            out.append(testo(e))
        for c in e:
            w(c)

    w(r)
    return out


def difetti_fonte_corretti(atto, pub, interno, fonti):
    I = (interno or {}).get("_interno", interno or {})
    voci = [e for e in (I.get("difetti_fonte_corretti") or []) if isinstance(e, dict)]
    if not voci:
        return []
    ordine = [n for n, _p in _nodi(pub)]
    pos = {n.get("id"): i for i, n in enumerate(ordine)}
    sca = list(I.get("scartato") or []) + [
        x for v in I.get("altre_fonti") or [] for x in ((v.get("registri") or {}).get("scartato") or [])
    ]
    pars = None
    s = pub.get("sorgente") or {}
    if s.get("scelta") == "docx" and (fonti or {}).get("source_raw"):
        import os

        p = os.path.join(fonti["source_raw"], s.get("file") or "")
        if os.path.exists(p):
            pars = _paragrafi_docx(p)
    out = []
    for e in voci:
        nid = "%s/%s" % (atto, e.get("partizione"))
        problemi = []
        wp_trovato = None
        i = pos.get(nid)
        n = ordine[i] if i is not None else None
        tx = str(e.get("testo") or "")
        if n is None:
            problemi.append("partizione assente nel pubblicato")
        else:
            tp = _piatto(n.get("testo"))
            if tp.endswith(_piatto(tx)):
                problemi.append("il testo e' ancora in coda alla partizione")
            if e.get("tipo") == "dividi":
                j = i + 1
                while j < len(ordine) and str(ordine[j].get("id", "")).startswith(nid + "/"):
                    j += 1
                cand = [ordine[x] for x in sorted({i + 1, j}) if x < len(ordine)]
                ok = False
                m = re.match(r"^\s*articolo\s+(\d+[\w-]*)\s*$", tx, re.I)
                for seg in cand:
                    if m:
                        if seg.get("tipo") == "articolo" and str(seg.get("num")) == m.group(1):
                            f0 = (seg.get("figli") or [None])[0]
                            if (
                                f0 is not None
                                and f0.get("tipo") == "comma"
                                and str(f0.get("num") or "").strip(".") == "1"
                            ):
                                ok = True
                            else:
                                problemi.append("l'articolo %s non comincia con il comma 1" % m.group(1))
                    elif any(_piatto(seg.get(c)) == _piatto(tx) for c in ("etichetta", "rubrica", "testo")):
                        ok = True
                if not ok:
                    problemi.append("il nodo dopo la partizione non e' «%s»" % tx)
            elif e.get("tipo") == "togli":
                if not any(
                    x.get("dove") == nid
                    and _piatto(x.get("testo")) == _piatto(tx)
                    and x.get("motivo") == "escluso_per_decisione"
                    for x in sca
                ):
                    problemi.append("nessuna voce di scartato «escluso_per_decisione» con questo testo nel punto")
            else:
                problemi.append("tipo sconosciuto %r" % e.get("tipo"))
            if pars is not None:
                try:
                    wp = int(e.get("wp"))
                except (TypeError, ValueError):
                    wp = None
                cerca = tp[-30:] + _piatto(tx)
                trovato = [k for k in range(len(pars)) if cerca in _piatto(pars[k])]
                if not trovato:
                    problemi.append("nel Word nessun paragrafo contiene la coda della partizione seguita dal testo")
                elif len(trovato) > 1:
                    problemi.append(
                        "nel Word piu' paragrafi (%s) con la coda della partizione seguita dal testo" % trovato
                    )
                wp_trovato = trovato
            else:
                problemi.append("Word della fonte non letto")
        out.append(
            {
                "atto": atto,
                "id": nid,
                "tipo": e.get("tipo"),
                "testo": tx,
                "wp": e.get("wp"),
                "paragrafi_word": wp_trovato,
                "esito": "verificata" if not problemi else "non verificata",
                "problemi": problemi,
            }
        )
    return out


def _ws(t):
    return " ".join(str(t or "").split())


def _senza_diacritici(t):
    return "".join(ch for ch in unicodedata.normalize("NFKD", str(t or "")) if not unicodedata.combining(ch))


RE_APOSTROFO_ACCENTO = re.compile(r"(?<=[aeiouAEIOU])['’](?=[^\w]|$)")


def _accenti(t):
    return RE_APOSTROFO_ACCENTO.sub("", _senza_diacritici(t))


def _alnum(t):
    return "".join(c.lower() for c in _senza_diacritici(t) if c.isalnum())


def _et(t):
    return re.sub(r"[\s().\-]", "", str(t or "")).lower()


def _unisci(a, sep, b):
    if sep.lstrip().startswith(";") and a.rstrip().endswith(";"):
        a = a.rstrip()[:-1]
    return a + sep + b


def voci_separate(atto, pub, interno):
    I = (interno or {}).get("_interno", interno or {})
    voci = [e for e in (I.get("voci_separate") or []) if isinstance(e, dict)]
    if not voci:
        return []
    nodi = {n["id"]: (n, p) for n, p in _nodi(pub)}
    nuova_di = {e.get("nuova"): e for e in voci}

    def radice(nid):
        vis = set()
        while nid in nuova_di and nid not in vis:
            vis.add(nid)
            nid = nuova_di[nid].get("id")
        return nid

    def testo(nid):
        n = nodi.get(nid, (None, None))[0]
        return (n or {}).get("testo") or ""

    def catena(da):
        r = radice(da)
        membri = [e for e in voci if radice(e.get("id")) == r and e.get("nuova") in nodi]
        padre = nodi.get(r, (None, None))[1]
        figli = [f.get("id") for f in ((padre or {}).get("figli") or [])]
        membri.sort(key=lambda e: figli.index(e["nuova"]) if e["nuova"] in figli else 10**6)
        pos = lambda x: figli.index(x) if x in figli else -1
        out = testo(da)
        for e in membri:
            if pos(e["nuova"]) > pos(da):
                out = _unisci(out, str(e.get("separatore") or ""), testo(e["nuova"]))
        return out

    out = []
    for e in voci:
        normalizzazione = None
        nid, nu = e.get("id"), e.get("nuova")
        n, pn = nodi.get(nid, (None, None))
        m, pm = nodi.get(nu, (None, None))
        problemi = []
        if n is None:
            problemi.append("id assente nel pubblicato")
        if m is None:
            problemi.append("nuova assente nel pubblicato")
        if n is not None and m is not None:
            if pn is not pm:
                problemi.append("nuova non sorella di id")
            else:
                figli = [f.get("id") for f in (pn.get("figli") or [])]
                i, j = figli.index(nid), figli.index(nu)
                tra = figli[i + 1 : j]
                if j <= i or any(x not in nuova_di for x in tra):
                    problemi.append("nuova non subito dopo id (o dopo altre voci separate della stessa catena)")
            if e.get("etichetta") and _et(e["etichetta"]) not in (_et(m.get("num")), _et(m.get("etichetta"))):
                problemi.append(
                    "etichetta dichiarata «%s», pubblicata «%s»" % (e["etichetta"], m.get("etichetta") or m.get("num"))
                )
        sep = str(e.get("separatore") or "")
        tf = e.get("testo_fonte")
        esito = "non verificata"
        if n is not None and m is not None and isinstance(tf, str):
            t_id = testo(nid)
            cand = [t_id + sep + testo(nu), _unisci(t_id, sep, testo(nu)), catena(nid), catena(radice(nid))]
            if _ws(tf) in set(_ws(c) for c in cand):
                esito, normalizzazione = "verificata", "nessuna"
            elif _ws(_accenti(tf)) in set(_ws(_accenti(c)) for c in cand):
                esito, normalizzazione = "verificata", "accenti"
            elif _alnum(tf) in set(_alnum(c) for c in cand):
                esito = "verificata a meno di spazi e punteggiatura"
            else:
                problemi.append("testo_fonte diverso da testo(id) + separatore + testo(nuova) e dalla catena")
        elif not isinstance(tf, str):
            problemi.append("testo_fonte assente")
        tfn = (I.get("testo_fonte") or {}).get(nu) or {}
        tfn = tfn.get("testo") if isinstance(tfn, dict) else None
        if isinstance(tfn, str) and isinstance(tf, str) and _ws(_accenti(tfn)) not in _ws(_accenti(tf)):
            problemi.append("testo_fonte della nuova non contenuto nel testo_fonte della voce")
        if problemi:
            esito = "non verificata"
        out.append(
            {
                "atto": atto,
                "id": nid,
                "nuova": nu,
                "etichetta": e.get("etichetta"),
                "separatore": sep,
                "testo": _breve(testo(nid), 60) + " | " + _breve(testo(nu), 60),
                "esito": esito,
                "normalizzazione": normalizzazione,
                "problemi": problemi,
            }
        )
    return out


def controlli_forma(json_pubblicato, interno, fonti, completezza=None, esito_completezza=None):
    pub = json.load(open(json_pubblicato, encoding="utf-8")) if isinstance(json_pubblicato, str) else json_pubblicato
    if isinstance(interno, str):
        interno = json.load(open(interno, encoding="utf-8"))
    if isinstance(completezza, str):
        completezza = importlib.import_module(completezza)
    atto = pub["id"]
    nodi = _nodi(pub)
    if not (esito_completezza is not None and hasattr(esito_completezza, "_fonti")) and completezza is not None:
        esito_completezza = completezza.completezza_grezza(pub, interno, dict(fonti), dettaglio=True)
    F3_ALLEGATI[atto] = []
    r3, an = f3(atto, pub, interno, fonti, completezza, esito_completezza)
    out = {
        "atto": atto,
        "F1": f1(atto, nodi),
        "F2": f2(atto, nodi),
        "F3": r3,
        "F4": f4(atto, nodi, _ids_allegati(pub)),
        "anomalie": an,
        "F3_allegati": list(F3_ALLEGATI.get(atto, [])),
        "F3_dichiarati": list(DICHIARATI.get(atto, [])),
        "voci_separate": voci_separate(atto, pub, interno),
        "F2_non_contati": list(F2_NON_CONTATI.get(atto, [])),
        "difetti_fonte_corretti": difetti_fonte_corretti(atto, pub, interno, fonti),
    }
    out["forma_della_fonte"] = forma_della_fonte(atto, pub, interno, out, esito_completezza)
    dich = dichiarazioni(atto, interno)
    ffd = {}
    for e in _forma_fonte_voci(interno):
        if e.get("id"):
            ffd.setdefault(e["id"], set()).add(str(e.get("controllo") or ""))
    for k in ("F1", "F2", "F3", "F4", "F3_allegati"):
        kc = "F3" if k == "F3_allegati" else k
        for c in out[k]:
            da = []
            for x in (c["id"], c.get("id_successivo")):
                if x:
                    da += [d for d in dich.get(x, []) if d != "forma_della_fonte" or kc in ffd.get(x, ())]
            if da:
                c["spiegato_da"] = sorted(set(da))
    ok_ff = {(v["id"], v["controllo"]) for v in out["forma_della_fonte"] if v.get("esito") == "verificata"}

    def spiegato(c):
        sd = c.get("spiegato_da") or []
        return any(d != "forma_della_fonte" for d in sd) or ("forma_della_fonte" in sd and (c["id"], "F1") in ok_ff)

    out["F1_non_spiegati"] = sum(1 for c in out["F1"] if not spiegato(c))
    return out
