"""Makes the numbered points of annexes citable partitions with ids from the source numbering."""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from parser.config import carica, pdf_assente, stesso_atto

ALFABETO = "abcdefghilmnopqrstuvz"
_ROMANI = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
TIPO_CONTENITORE = {"parte": "parte", "sezione": "sezione", "capitolo": "capo"}


def _cfg() -> dict:
    return carica()["punti_allegati"]


def _romano(s: str) -> int | None:
    if s.isdigit():
        return int(s)
    if not s or any(c not in _ROMANI for c in s.upper()):
        return None
    v = [_ROMANI[c] for c in s.upper()]
    return sum(-a if i + 1 < len(v) and a < v[i + 1] else a for i, a in enumerate(v))


def ordinale_lettera(l: str) -> int | None:
    l = l.lower()
    if len(l) == 2 and l[0] == l[1] and l[0] in ALFABETO:
        return len(ALFABETO) + ALFABETO.index(l[0]) + 1
    if l in ALFABETO:
        return ALFABETO.index(l) + 1
    return "abcdefghijklmnopqrstuvwxyz".index(l) + 1 if len(l) == 1 and l.isalpha() else None


def _ord(c: str) -> int | None:
    return int(c) if c.isdigit() else None


def et_testo(m, t: str):
    resto = t[m.end() :]
    if resto and not t[m.end() - 1].isspace() and not resto[0].isspace():
        return None, t
    return m.group(0).strip(), resto.strip() or None


def e_titolo(t: str | None) -> bool:
    return bool(t) and len(t) <= _cfg()["titolo_massimo"] and not re.search(r"[.;:,]\s*$", t)


class Unita:
    def __init__(self, tipo, num, indice=None, etichetta=None, testo=None, implicito=False, da_verificare=False):
        self.tipo, self.num, self.indice = tipo, num, indice
        self.etichetta, self.testo = etichetta, testo
        self.implicito, self.da_verificare = implicito, da_verificare
        self.figli = []
        self.chiave = None
        self.rubrica = None
        self.fonte = None


def _segmento(u: "Unita") -> str | None:
    from parser.schema import segmento

    return None if u.num is None else segmento(u.tipo, u.num)


def chiavi(radice: "Unita"):
    def rec(u, segs, tipi):
        for s in u.figli:
            if not isinstance(s, Unita):
                continue
            sg, tp = segs + [_segmento(s)], tipi + [s.tipo]
            if s.num is not None:
                tenuti = [
                    x for k, x in enumerate(sg) if not (tp[k] == "punto" and k + 1 < len(tp) and tp[k + 1] == "punto")
                ]
                s.chiave = "/".join(tenuti)
            rec(s, sg, tp)

    rec(radice, [], [])


def _tutte(u):
    for s in u.figli:
        if isinstance(s, Unita):
            yield s
            yield from _tutte(s)


def _voci_di_indice(figli: list[tuple]) -> set[int]:
    rx = re.compile(_cfg()["regex"]["indice"])
    for h, voce in enumerate(figli):
        tipo, t = voce[0], voce[1]
        if tipo == "paragrafo" and t and rx.match(t.strip()) and h + 1 < len(figli):
            prima = (figli[h + 1][1] or "").strip()
            for j in range(h + 2, len(figli)):
                if (figli[j][1] or "").strip() == prima and prima:
                    return set(range(h + 1, j))
            return set()
    return set()


def _con_suffisso(pattern: str):
    base = pattern[:-2] if pattern.endswith(r"\b") else pattern
    return re.compile(base + r"(?:-(?P<sfx>%s))?\b" % "|".join(carica()["suffissi_latini"]))


def piano(figli: list[tuple], correzioni: list[dict] | None = None):
    correzioni = correzioni or []
    rx = {k: re.compile(v) for k, v in _cfg()["regex"].items()}
    rx["contenitore"] = _con_suffisso(_cfg()["regex"]["contenitore"])
    if any(v[0] not in ("paragrafo", "tabella", "figura") for v in figli):
        return None
    indice = _voci_di_indice(figli)
    radice = Unita("allegato", None)
    anomalie, usate = [], []
    fratelli = defaultdict(lambda: None)
    viste = Counter()
    st = {
        "cont": None,
        "parte": None,
        "punti": {},
        "dec": None,
        "num": None,
        "let": None,
        "commi": None,
        "prec": None,
        "prec_numerato": False,
        "prec_indice": None,
        "prec_contenitore": None,
        "titoli": [],
    }

    def aggiungi(u, gen, ordn, mostra):
        k = (id(gen), u.tipo)
        p = fratelli[k]
        if ordn is not None and ((p is None and ordn != 1) or (p is not None and ordn != p + 1)):
            anomalie.append({"tipo": "salto", "unita": u, "dopo": p, "viene": mostra})
        if ordn is not None:
            fratelli[k] = ordn
        gen.figli.append(u)

    def base():
        return st["cont"] or radice

    def apri(u, gen, ordn):
        aggiungi(u, gen, ordn, u.num)
        st.update(cont=u, punti={}, dec=None, num=None, let=None, commi=None)

    def contenitore(u, ordn):
        if u.tipo in ("parte", "capo"):
            apri(u, radice, ordn)
            st["parte"] = u
        else:
            apri(u, st["parte"] or radice, ordn)

    def sezione_implicita(titolo=None, num=None, rubrica=None):
        gen = st["parte"] or radice
        n_sez = sum(1 for s in gen.figli if isinstance(s, Unita) and s.tipo == "sezione")
        if n_sez == 0:
            s1 = Unita("sezione", "1", None, implicito=True)
            s1.figli, gen.figli = gen.figli, [s1]
            fratelli[(id(gen), "sezione")] = 1
            n_sez = 1
        s = Unita("sezione", num or str(n_sez + 1), None, implicito=True)
        if rubrica:
            s.rubrica, s.fonte, s.implicito = " ".join(figli[k][1].strip() for k in rubrica), rubrica[0], False
            anomalie.append({"tipo": "titolo incollato", "unita": s, "paragrafi": list(rubrica), "resta": None})
        if titolo is not None:
            s.figli.append(titolo)
        apri(s, gen, _romano(num) if num else n_sez + 1)

    def punto(comp, i, et, testo, implicito=False):
        b = base()
        u = Unita("punto", ".".join(comp), i, et, testo, implicito=implicito)
        gen = b
        for j in range(1, len(comp)):
            pref = ".".join(comp[:j])
            if pref not in st["punti"]:
                imp = Unita("punto", pref, None, None, None, implicito=True)
                aggiungi(imp, gen, _ord(comp[j - 1]), pref)
                st["punti"][pref] = imp
            gen = st["punti"][pref]
        aggiungi(u, gen, _ord(comp[-1]), u.num)
        st["punti"][u.num] = u
        st.update(dec=u, num=None, let=None, commi=None)

    def numero(gen, k, i, et, testo, da_verificare):
        u = Unita("numero", str(k), i, et, testo, da_verificare=da_verificare)
        aggiungi(u, gen, k, str(k))
        st["commi"]["ultimo"] = k
        st.update(num=u, let=None)
        if da_verificare:
            anomalie.append({"tipo": "da verificare", "unita": u})

    def classifica(s):
        mc = rx["contenitore"].match(s) or rx["capitolo"].match(s) or rx["sottoallegato"].match(s)
        md = rx["punto"].match(s) if not mc else None
        ms = rx["sezione_lettera"].match(s) if not (mc or md) else None
        ml = rx["lettera"].match(s) if not (mc or md or ms) else None
        mt = rx["trattino"].match(s) if not (mc or md or ms or ml) else None
        return mc, md, ms, ml, mt

    for i, voce in enumerate(figli):
        tipo, t = voce[0], (voce[1] or "").strip()
        word = (voce[2] if len(voce) > 2 else None) or ""
        par = tipo == "paragrafo"
        c = None
        if par:
            cand = [x for x in correzioni if t.startswith(x["paragrafo"])]
            for x in cand:
                viste[x["paragrafo"]] += 1
            cand = [x for x in cand if x.get("occorrenza", viste[x["paragrafo"]]) == viste[x["paragrafo"]]]
            if len(cand) > 1:
                raise ValueError("correzioni dei punti ambigue per il paragrafo «%s»" % t[:60])
            c = cand[0] if cand else None
        if c is not None:
            usate.append(c)
        dec = mc = ms = ml = mt = et_word = None
        if c is not None and c["tipo"] == "sezione":
            sezione_implicita(num=c.get("num"))
        if c is not None and c["tipo"] == "punto_mancante":
            punto(c["punto"].split("."), None, None, None, implicito=True)
        if c is not None and c["tipo"] == "numero":
            if not t.startswith(c["etichetta"]):
                raise ValueError(
                    "correzione dei punti: il paragrafo «%s» non comincia con «%s»" % (t[:60], c["etichetta"])
                )
            dec = (c["numero"], c["etichetta"], t[len(c["etichetta"]) :].strip() or None)
        elif par and i not in indice and (c is None or c["tipo"] != "testo"):
            mc, md, ms, ml, mt = classifica(t)
            et_word = None
            if not (mc or md or ms or ml or mt) and word.strip():
                w = word.strip()
                _, wd, _, wl, _ = classifica(w + " " + t)
                if wl is not None and wl.group(0).strip() == w:
                    ml, et_word = wl, w
                elif wd is not None and wd.group(0).strip() == w:
                    if wd.group("num") is not None:
                        md, et_word = wd, w
            if md:
                dec = (md.group("num") or md.group("uno"),) + ((None, t) if et_word else et_testo(md, t))
        numerato = True
        if mc:
            g = mc.groupdict()
            tipo_c = TIPO_CONTENITORE[g["parola"].lower()] if g.get("parola") else "sezione"
            n = g["n"] + ("-" + g["sfx"] if g.get("sfx") else "")
            contenitore(Unita(tipo_c, n, i, *et_testo(mc, t)), _romano(n))
        elif ms:
            l = ms.group("l")
            u = Unita("sezione", l, i, *et_testo(ms, t))
            contenitore(u, _romano(l) if len(l) > 1 else ordinale_lettera(l))
        elif dec:
            num, et, testo = dec
            comp = num.split(".")
            cm = st["commi"]
            if cm is not None and len(comp) == 1 and comp[0].isdigit() and int(comp[0]) == cm["ultimo"] + 1:
                numero(cm["punto"], int(comp[0]), i, et, testo, cm["da_verificare"])
            elif len(comp) == 1 and comp[0] == "1" and any("." not in k for k in st["punti"]):
                d = st["dec"]
                titolo_prima = (not st["prec_numerato"]) and e_titolo(st["prec"])
                if d is not None and (d.testo is None or e_titolo(d.testo)) and not titolo_prima:
                    st["commi"] = {"punto": d, "ultimo": 0, "da_verificare": False}
                    numero(d, 1, i, et, testo, False)
                elif titolo_prima:
                    titolo = st["prec_indice"]
                    cont_t = st["prec_contenitore"]
                    prima = []
                    for k, c_k in reversed(st["titoli"][:-1]):
                        if c_k is not cont_t:
                            break
                        prima.insert(0, k)
                    cont_t.figli.remove(titolo)
                    for k in prima:
                        cont_t.figli.remove(k)
                    sezione_implicita(titolo, rubrica=prima)
                    punto(comp, i, et, testo)
                else:
                    gen = d or base()
                    st["commi"] = {"punto": gen, "ultimo": 0, "da_verificare": True}
                    numero(gen, 1, i, et, testo, True)
            else:
                punto(comp, i, et, testo)
        elif ml:
            gen = st["num"] or st["dec"] or base()
            u = Unita("lettera", ml.group("l"), i, *((None, t) if et_word else et_testo(ml, t)))
            aggiungi(u, gen, ordinale_lettera(ml.group("l")), ml.group("l"))
            st["let"] = u
        elif mt:
            gen = st["let"] or st["num"] or st["dec"] or base()
            gen.figli.append(Unita("trattino", None, i, *et_testo(mt, t)))
        else:
            numerato = False
            cont = st["let"] or st["num"] or st["dec"] or base()
            cont.figli.append(i)
            st["prec_contenitore"] = cont
        if numerato or not par or not e_titolo(t):
            st["titoli"] = []
        if par and not numerato and e_titolo(t):
            st["titoli"].append((i, st["prec_contenitore"]))
        st["prec"], st["prec_numerato"], st["prec_indice"] = t, numerato, i
    if not any(isinstance(u, Unita) for u in radice.figli):
        return None
    titoli_incollati(radice, figli, anomalie)
    chiavi(radice)
    visti = Counter(s.chiave for s in _tutte(radice) if s.chiave)
    for k, n in sorted(visti.items()):
        if n > 1:
            anomalie.append(
                {
                    "tipo": "duplicato",
                    "chiave": k,
                    "volte": n,
                    "paragrafi": [s.indice for s in _tutte(radice) if s.chiave == k],
                }
            )
    return radice, anomalie, usate


def titoli_incollati(radice: "Unita", figli: list, anomalie: list):
    ordine = []

    def visita(u):
        for x in u.figli:
            ordine.append((u, x))
            if isinstance(x, Unita):
                visita(x)

    visita(radice)
    for k, (_, u) in enumerate(ordine):
        if not (isinstance(u, Unita) and u.tipo == "punto" and u.implicito) or k == 0:
            continue
        cont, prec = ordine[k - 1]
        t = (figli[prec][1] or "").strip() if isinstance(prec, int) else (prec.testo or "")
        m = re.search(r"(?:^|\s)%s\.?\s+(?=[A-ZÀ-Ý])" % re.escape(u.num), t)
        if m is None or not e_titolo(t[m.end() :]):
            continue
        titolo, resta = t[m.end() :].strip(), t[: m.start()].rstrip()
        u.etichetta, u.rubrica, u.implicito = t[m.start() : m.end()].strip(), titolo, False
        if isinstance(prec, int):
            u.fonte = prec
            if not resta:
                cont.figli.remove(prec)
            anomalie.append({"tipo": "titolo incollato", "unita": u, "paragrafi": [prec], "resta": resta or None})
        else:
            u.fonte = prec.indice
            prec.testo = resta or None
            anomalie.append({"tipo": "titolo incollato", "unita": u, "paragrafi": [], "resta": resta or None})


def correzioni_per(atto_id: str, num_allegato) -> list[dict]:
    from parser.schema import norm_num

    return [
        c
        for c in _cfg()["correzioni"]
        if stesso_atto(c["atto"], atto_id)
        and norm_num("allegato", str(c["allegato"])) == norm_num("allegato", str(num_allegato))
    ]


MASSIMO_ALLEGATI_PIATTI = 5


def piatti_per(atto_id: str, num_allegato) -> list[dict]:
    from parser.schema import norm_num

    voci = _cfg().get("allegati_piatti") or []
    if len(voci) > MASSIMO_ALLEGATI_PIATTI:
        raise ValueError(
            "punti_allegati.allegati_piatti ha %d voci (al massimo %d): ogni voce e una correzione "
            "dichiarata per atto, con la prova" % (len(voci), MASSIMO_ALLEGATI_PIATTI)
        )
    for c in voci:
        if not c.get("atto") or not c.get("allegato") or not c.get("motivo") or not c.get("prova"):
            raise ValueError("punti_allegati.allegati_piatti: ogni voce vuole atto, allegato, motivo e prova (%r)" % c)
    dati = [
        c
        for c in voci
        if stesso_atto(c["atto"], atto_id)
        and norm_num("allegato", str(c["allegato"])) == norm_num("allegato", str(num_allegato))
    ]
    if len(dati) > 1:
        raise ValueError("%s, allegato %s: piu voci in punti_allegati.allegati_piatti" % (atto_id, num_allegato))
    return dati


def chiave(s: str | None) -> str:
    import unicodedata

    return "".join(c.lower() for c in unicodedata.normalize("NFKD", s or "") if c.isalnum())


def dalla_gazzetta(allegato: dict, atto_id: str):
    import hashlib

    import pypdfium2 as pdfium

    from parser.config import percorso
    from parser.schema import norm_num

    voci = [
        c
        for c in carica()["correzioni_dalla_gazzetta"]
        if stesso_atto(c["atto"], atto_id)
        and norm_num("allegato", str(c["allegato"])) == norm_num("allegato", str(allegato["num"]))
    ]
    non_pertinenti = []
    for c in voci:
        if not any(
            chiave(n.get("testo")) == chiave(p["akn"])
            for p in c["paragrafi"]
            for n in allegato["figli"]
            if n["tipo"] == "paragrafo"
        ):
            non_pertinenti.append(
                {
                    "allegato": str(allegato["num"]),
                    "atto_voce": c["atto"],
                    "motivo": "nessuno dei %d paragrafi dichiarati sta nell'allegato" % len(c["paragrafi"]),
                }
            )
            continue
        g = c["gazzetta"]
        pdf = percorso(g["radice"]) / g["file"]
        kgu = None
        if not pdf.is_file():
            pdf_assente(pdf)
        elif hashlib.sha256(pdf.read_bytes()).hexdigest() != g["sha256"]:
            raise ValueError("%s: il fascicolo della Gazzetta non ha lo sha256 della configurazione" % pdf)
        else:
            doc = pdfium.PdfDocument(str(pdf))
            kgu = chiave(" ".join(doc[p - 1].get_textpage().get_text_range() for p in g["pagine"]))
        for p in c["paragrafi"]:
            cand = [
                n for n in allegato["figli"] if n["tipo"] == "paragrafo" and chiave(n.get("testo")) == chiave(p["akn"])
            ]
            if len(cand) != 1:
                raise ValueError(
                    "%s, allegato %s: paragrafo «%s» trovato %d volte"
                    % (atto_id, allegato["num"], p["akn"][:60], len(cand))
                )
            n = cand[0]
            t = n["testo"]
            for vecchio, nuovo in p["modifiche"]:
                if t.count(vecchio) != 1:
                    raise ValueError(
                        "%s, allegato %s: «%s» c'è %d volte nel paragrafo «%s»"
                        % (atto_id, allegato["num"], vecchio, t.count(vecchio), t[:60])
                    )
                t = t.replace(vecchio, nuovo)
            if kgu is not None and chiave(t) not in kgu:
                raise ValueError(
                    "%s, allegato %s: il testo corretto «%s» non sta in %s, pp. %s"
                    % (atto_id, allegato["num"], t[:60], g["descrizione"], g["pagine"])
                )
            n["_dalla_gazzetta"] = {
                "testo_akn": n["testo"],
                "testo": t,
                "modifiche": p["modifiche"],
                "gazzetta": dict(g),
                "edizione": c["edizione"],
            }
            n["testo"] = t
    return non_pertinenti


def forma_di_ricerca(allegato: dict) -> str | None:
    nome = (allegato.get("_prov") or {}).get("nome") if isinstance(allegato.get("_prov"), dict) else None
    if not nome or not (carica().get("normattiva") or {}).get("allegato_forme_ricerca"):
        return None
    from parser.lettori.akn import forma_ricerca

    return forma_ricerca(nome)


def applica(allegato: dict, atto_id: str, interno: dict) -> bool:
    np_ = dalla_gazzetta(allegato, atto_id)
    if np_:
        pa = interno.setdefault("punti_allegati", {"allegati": {}, "salti": [], "da_verificare": [], "correzioni": []})
        pa.setdefault("gazzetta_non_pertinenti", []).extend(np_)
    figli = allegato["figli"]
    num_all = allegato["num"]
    for c in piatti_per(atto_id, num_all):
        pa = interno.setdefault("punti_allegati", {"allegati": {}, "salti": [], "da_verificare": [], "correzioni": []})
        pa.setdefault("piatti", []).append({"allegato": str(num_all), "motivo": c["motivo"], "prova": c["prova"]})
        return False
    r = piano(
        [
            (
                n["tipo"],
                n.get("testo") if n["tipo"] == "paragrafo" else None,
                n.get("etichetta_generata") if n["tipo"] == "paragrafo" else None,
            )
            for n in figli
        ],
        correzioni_per(atto_id, num_all),
    )
    if r is None:
        return False
    radice, anomalie, usate = r
    dup = [a for a in anomalie if a["tipo"] == "duplicato"]
    forma = forma_di_ricerca(allegato) if dup else None
    if dup:
        pa = interno.setdefault("punti_allegati", {"allegati": {}, "salti": [], "da_verificare": [], "correzioni": []})
        pa.setdefault("piatti", []).append(
            {
                "allegato": str(num_all),
                "motivo": (
                    "forma di ricerca «%s» con id dei punti ripetuti: resta a paragrafi "
                    "(regola generale B7-2, ramo di ricerca)" % forma
                )
                if forma
                else "id dei punti ripetuti senza una correzione dichiarata: resta a paragrafi (regola B7-2 estesa "
                "a ogni allegato, "
                "N1 correzione 2)",
                "prova": "; ".join("%s ×%d" % (a["chiave"], a["volte"]) for a in dup)[:300],
            }
        )
        return False

    def nodo(u):
        if u.indice is not None:
            n = figli[u.indice]
            n["tipo"], n["num"], n["etichetta"], n["testo"] = u.tipo, u.num, u.etichetta, u.testo
        elif u.rubrica is not None:
            n = {
                "tipo": u.tipo,
                "num": u.num,
                "figli": [],
                "testo": None,
                "etichetta": u.etichetta,
                "rubrica": u.rubrica,
            }
            if u.fonte is not None and figli[u.fonte].get("_prov") is not None:
                n["_prov"] = figli[u.fonte]["_prov"]
        else:
            n = {
                "tipo": u.tipo,
                "num": u.num,
                "figli": [],
                "testo": None,
                "etichetta": None,
                "etichetta_generata": (u.num + ".") if u.tipo == "punto" else None,
                "implicito": True,
            }
        n["figli"] = [nodo(s) if isinstance(s, Unita) else figli[s] for s in u.figli]
        return n

    for a in anomalie:
        if a["tipo"] == "titolo incollato" and a["resta"] is not None and a["paragrafi"]:
            figli[a["paragrafi"][0]]["testo"] = a["resta"]
    allegato["figli"] = [nodo(s) if isinstance(s, Unita) else figli[s] for s in radice.figli]
    tutte = list(_tutte(radice))
    pa = interno.setdefault("punti_allegati", {"allegati": {}, "salti": [], "da_verificare": [], "correzioni": []})
    pa["allegati"][str(num_all)] = dict(Counter(("%s implicito" % u.tipo) if u.implicito else u.tipo for u in tutte))
    pa["salti"] += [
        {
            "allegato": str(num_all),
            "unita": a["unita"].chiave,
            "etichetta": a["unita"].etichetta,
            "dopo": a["dopo"],
            "viene": a["viene"],
        }
        for a in anomalie
        if a["tipo"] == "salto"
    ]
    pa["da_verificare"] += [
        {
            "allegato": str(num_all),
            "unita": a["unita"].chiave,
            "etichetta": a["unita"].etichetta,
            "testo": (a["unita"].testo or "")[:80],
        }
        for a in anomalie
        if a["tipo"] == "da verificare"
    ]
    pa["correzioni"] += [{"allegato": str(num_all), "paragrafo": c["paragrafo"], "tipo": c["tipo"]} for c in usate]
    pa.setdefault("titoli_incollati", [])
    pa["titoli_incollati"] += [
        {
            "allegato": str(num_all),
            "unita": a["unita"].chiave,
            "rubrica": a["unita"].rubrica,
            "etichetta": a["unita"].etichetta,
            "resta": a["resta"],
        }
        for a in anomalie
        if a["tipo"] == "titolo incollato"
    ]
    return True
