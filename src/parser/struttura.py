"""Structural layer shared by the AKN and Word readers: containers, articles, paragraphs, letters, headings."""

from __future__ import annotations

import re
from collections import Counter

from parser.config import carica, stesso_atto
from parser.schema import RANGO, VERSIONE, costruisci_id, norm_num
from parser.testo import forme_escluse, normalizza_accenti, spazi_punteggiatura


def _suffissi() -> str:
    forme = set(carica()["suffissi_latini"]) | set((carica().get("sinonimi_suffissi") or {}))
    forme |= {"%s-decies" % p for p in ("bis", "ter", "quater", "quinquies", "sexies", "septies", "octies", "novies")}
    return "|".join(sorted(forme, key=len, reverse=True))


def _numerale() -> str:
    parole = "|".join(sorted(carica()["ordinali"], key=len, reverse=True))
    return r"(?:[IVXLCDM]+|\d+|(?i:%s))" % parole


def rx_contenitore():
    return re.compile(
        r"\b(?i:(libro|parte|titolo|capo|sezione))\s+(%s(?:[\s-]*(?i:%s))?)(?![\w'’])" % (_numerale(), _suffissi())
    )


def num_contenitore(raw: str) -> str:
    base = raw.strip()
    m = re.match(r"^(\w+)(.*)$", base)
    parola, resto = m.group(1), m.group(2)
    ordinali = carica()["ordinali"]
    if parola.lower() in ordinali:
        return str(ordinali[parola.lower()]) + resto
    return base


def contenitori(testo: str) -> tuple[str, list[dict]]:
    rx = rx_contenitore()
    trovati = list(rx.finditer(testo))
    if not trovati:
        return testo.strip(), []
    out = []
    for i, m in enumerate(trovati):
        fine = trovati[i + 1].start() if i + 1 < len(trovati) else len(testo)
        sep = re.match(r"[\s\-–—.:]*", testo[m.end() : fine]).group(0)
        out.append(
            {
                "tipo": m.group(1).lower(),
                "etichetta": (m.group(0) + sep).strip(),
                "num": num_contenitore(m.group(2)),
                "rubrica": testo[m.end() + len(sep) : fine].strip() or None,
            }
        )
    return testo[: trovati[0].start()].strip(), out


def separa_maiuscolo(testo: str) -> tuple[str, str]:
    parole = testo.split()
    i = 0
    while i < len(parole) and any(c.isalpha() for c in parole[i]) and parole[i] == parole[i].upper():
        i += 1
    while i < len(parole) and not any(c.isalpha() for c in parole[i]):
        i += 1
    if i == 0 and parole:
        return "", testo.strip()
    return " ".join(parole[:i]).strip(), " ".join(parole[i:]).strip()


def rx_articolo():
    return re.compile(r"^\s*((?i:art(?:icolo)?)\.?\s*(\d{1,4}(?:[\s.-]*(?i:%s))?)\b\.?)\s*([-–—:.]?)\s*" % _suffissi())


def articolo(testo: str) -> tuple[str, str, str] | None:
    m = rx_articolo().match(testo)
    if not m:
        return None
    resto = testo[m.end() :]
    if not m.group(3) and resto and (resto[0] in ",;" or resto[0].islower()):
        return None
    try:
        num = norm_num("articolo", m.group(2))
    except ValueError:
        return None
    return testo[: m.end()].strip(), num, testo[m.end() :].strip()


def successivo(tipo: str, a: str, b: str) -> bool:
    suff = carica()["suffissi_latini"]
    ba, _, sa = a.partition("-")
    bb, _, sb = b.partition("-")
    if not (ba.isdigit() and bb.isdigit()):
        return False
    if bb == ba:
        if not sb:
            return False
        return (not sa and sb == suff[0]) or (sa in suff and sb in suff and suff.index(sb) == suff.index(sa) + 1)
    return int(bb) == int(ba) + 1 and not sb


def commi_seguenti(testo: str, num: str) -> tuple[str, list[tuple[str, str, str]]]:
    s = _suffissi()
    rx = re.compile(
        r"(?<=[.;:])\s+(\d{1,3}(?:\s*-\s*(?:%s)|[\s-]*(?:%s))?)(?:\.\s*(?=[A-ZÀ-Ý(«])|\s+(?=\(*\s*COMM[AI]\s+(?:ABROGAT|"
        r"SOPPRESS)))" % (s, s)
    )
    pezzi, inizio, corrente = [], None, num
    for m in rx.finditer(testo or ""):
        try:
            n = norm_num("comma", m.group(1))
        except ValueError:
            continue
        if successivo("comma", corrente, n):
            pezzi.append(
                (m.start(), m.end(), m.group(1).strip() + ("." if testo[m.end(1) : m.end()].strip() == "." else ""), n)
            )
            corrente = n
    if not pezzi:
        return testo, []
    out = []
    for k, (a, b, et, n) in enumerate(pezzi):
        fine = pezzi[k + 1][0] if k + 1 < len(pezzi) else len(testo)
        out.append((et, n, testo[b:fine].strip()))
    return testo[: pezzi[0][0]].strip(), out


def commi_decimali(testo: str, num: str) -> tuple[str, list[tuple[str, str, str]]]:
    rx = re.compile(r"(?<=[.;:])\s+(%s\.(\d{1,2}))\.\s*(?=[A-ZÀ-Ý(«])" % re.escape(str(num)))
    pezzi, atteso = [], 1
    for m in rx.finditer(testo or ""):
        if int(m.group(2)) == atteso:
            pezzi.append(m)
            atteso += 1
    if not pezzi:
        return testo, []
    out = []
    for k, m in enumerate(pezzi):
        fine = pezzi[k + 1].start() if k + 1 < len(pezzi) else len(testo)
        out.append((m.group(1) + ".", m.group(1), testo[m.end() : fine].strip()))
    return testo[: pezzi[0].start()].strip(), out


def numeri_in_linea(testo: str, tipo: str = "numero", punto: bool = False) -> tuple[str, list[tuple[str, str, str]]]:
    s = _suffissi()
    if tipo == "lettera":
        alfabeto = carica()["alfabeto_giuridico"]
        rx = re.compile(r"(?<=[:;])\s*([%s](?:[\s-]*(?:%s))?)(\))\s+" % (alfabeto, s))
        primo = "a"
    else:
        chiusa = r"(\)|\.(?!\d))" if punto else r"(\))"
        rx = re.compile(r"(?<=[:;])\s*(\d{1,3}(?:[\s-]*(?:%s))?)%s\s+" % (s, chiusa))
        primo = "1"
    pezzi, corrente = [], None
    for m in rx.finditer(testo or ""):
        try:
            n = norm_num(tipo, m.group(1))
        except ValueError:
            continue
        if corrente is None:
            if n == primo and testo[: m.start()].rstrip().endswith(":"):
                pezzi.append((m.start(), m.end(), m.group(1).strip() + m.group(2), n))
                corrente = n
        elif lettera_successiva(corrente, n) if tipo == "lettera" else successivo(tipo, corrente, n):
            pezzi.append((m.start(), m.end(), m.group(1).strip() + m.group(2), n))
            corrente = n
    if len(pezzi) < (1 if punto else 2):
        return testo, []
    out = []
    for k, (a, b, et, n) in enumerate(pezzi):
        fine = pezzi[k + 1][0] if k + 1 < len(pezzi) else len(testo)
        out.append((et, n, testo[b:fine].strip()))
    return testo[: pezzi[0][0]].strip(), out


def classifica(riga: str) -> tuple[str, str | None, str | None, str]:
    s = _suffissi()
    alfabeto = carica()["alfabeto_giuridico"]
    for tipo, rx in (
        ("comma", r"^\s*(\d{1,3}(?:[\s-]*(?:%s))?)\.\s*(?=\S)" % s),
        ("lettera", r"^\s*([%s](?:[\s-]*(?:%s))?)\)\s*" % (alfabeto, s)),
        ("lettera", r"^\s*([%s](?:[\s-]*(?:%s))?)\.\s+(?=[a-zà-ÿ])" % (alfabeto, s)),
        ("numero", r"^\s*(\d{1,3}(?:[\s-]*(?:%s))?)\)\s*" % s),
    ):
        m = re.match(rx, riga)
        if not m and tipo == "comma":
            m = re.match(r"^\s*(\d{1,3}(?:[\s-]*(?:%s))?)\s+(?=\(*\s*COMM[AI]\s+(?:ABROGAT|SOPPRESS))" % s, riga)
        if m:
            resto = riga[m.end() :].strip()
            if resto[:1] in (",", ";", ":", ".", ")"):
                return "testo", None, None, riga.strip()
            return tipo, norm_num(tipo, m.group(1)), m.group(0).strip(), resto
    return "testo", None, None, riga.strip()


def comma_atteso(articolo: dict | None, num: str) -> bool:
    if articolo is None:
        return False
    commi = [f["num"] for f in articolo["figli"] if f["tipo"] == "comma"]
    base, _, suff = num.partition("-")
    if not commi:
        return base == "1" and not suff
    ult_base = commi[-1].partition("-")[0]
    if not (base.isdigit() and ult_base.isdigit()):
        return False
    return (int(base) > int(ult_base)) or (base == ult_base and bool(suff))


def lettera_successiva(a: str, b: str) -> bool:
    alfabeto = carica()["alfabeto_giuridico"]
    ba, _, sa = a.partition("-")
    bb, _, sb = b.partition("-")
    if ba not in alfabeto or bb not in alfabeto:
        return False
    if bb == ba:
        return bool(sb) and not sa
    return alfabeto.index(bb) == alfabeto.index(ba) + 1 and not sb


def comma_o_testo(costruttore, num, etichetta, prov) -> bool:
    if comma_atteso(costruttore.art, num):
        return True
    ultimi = [f["num"] for f in (costruttore.art or {}).get("figli", []) if f["tipo"] == "comma"]
    costruttore.dubbio(
        str(prov),
        "comma «%s» fuori sequenza (dopo %s): trattato come testo"
        % (etichetta, ultimi[-1] if ultimi else "nessun comma"),
    )
    return False


def registra_scarto(interno: dict, atto_id: str, dove, testo, motivo, dettaglio, file=None, sha256=None):
    if not (testo and str(testo).strip()):
        return
    voce = {
        "dove": _dove_completo(atto_id, dove),
        "testo": str(testo).strip(),
        "motivo": motivo,
        "dettaglio": dettaglio,
    }
    if file is not None:
        if sha256 is None:
            raise ValueError("voce di scartato con il file %s senza sha256" % file)
        voce.update(file=file, sha256=sha256)
    interno.setdefault("scartato", []).append(voce)


def _dove_completo(atto_id: str, dove) -> str:
    d = str(dove)
    if not d.startswith(atto_id + "/"):
        d = "%s/%s" % (atto_id, d)
    m = re.match(r"^([^/]+/)all-([^/]+)(.*)$", d)
    if m:
        d = "%sall-%s%s" % (m.group(1), norm_num("allegato", m.group(2)), m.group(3))
    return d


def nel_file(prov: dict) -> dict:
    chiavi = [k for k in ("eId", "elemento", "nome") if k in prov]
    if not chiavi:
        raise ValueError("provenienza senza eId, elemento né nome: %s" % prov)
    return {chiavi[0]: prov[chiavi[0]]}


REGISTRI = ("testo_fonte", "apparato", "scartato", "spostato")


def registri_vuoti() -> dict:
    return {"testo_fonte": {}, "apparato": {}, "scartato": [], "spostato": []}


def _sha256_file(percorso_file: str) -> str:
    import hashlib

    if percorso_file not in _SHA256:
        _SHA256[percorso_file] = hashlib.sha256(open(percorso_file, "rb").read()).hexdigest()
    return _SHA256[percorso_file]


_SHA256: dict = {}


def registra_altra_fonte(
    interno: dict,
    atto_id: str,
    dove: list,
    file,
    punto: dict,
    motivo: str,
    registri: dict,
    parte: str = "tutto",
    da: str | None = None,
):
    from pathlib import Path

    if motivo not in carica()["completezza_grezza"]["motivi_altra_fonte"]:
        raise ValueError("altra fonte: motivo %r fuori dall'elenco di configurazione" % motivo)
    if parte not in ("tutto", "rubrica", "intestazione"):
        raise ValueError("altra fonte: parte %r" % parte)
    if len(punto) != 1 or next(iter(punto)) not in ("eId", "elemento", "nome"):
        raise ValueError("altra fonte: punto del file %r" % punto)
    if set(registri) != set(REGISTRI):
        raise ValueError("altra fonte: registri con le chiavi %s" % sorted(registri))
    f = Path(file)
    ids = [_dove_completo(atto_id, d) for d in dove]
    ids = [d for d in ids if not any(d.startswith(x + "/") for x in ids)]
    interno.setdefault("altre_fonti", []).append(
        {
            "dove": ids,
            "file": f.name,
            "sha256": _sha256_file(str(f.resolve())),
            "nel_file": dict(punto),
            "parte": parte,
            "motivo": motivo,
            "registri": registri,
        }
    )
    if da is not None:
        if len(ids) != 1:
            raise ValueError("altra fonte: «da» vale per un nodo solo, non %s" % ids)
        interno["altre_fonti"][-1]["da"] = da


def chiave_testo(s: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", (s or "").lower())
    return re.sub(r"[\W_]+", "", "".join(c for c in s if not unicodedata.combining(c)))


def chiave_o_testo(s: str) -> str:
    return chiave_testo(s) or (s or "").strip()


def registra_spostamento(interno: dict, atto_id: str, dove, testo, motivo):
    if not (testo and str(testo).strip()):
        return
    interno.setdefault("spostato", []).append(
        {"dove": _dove_completo(atto_id, dove), "testo": str(testo).strip(), "motivo": motivo}
    )


def _senza_spazi(t: str) -> str:
    return re.sub(r"\s+", "", t or "")


class Costruttore:
    def __init__(self, atto_id: str):
        self.atto_id = atto_id
        self.radice = []
        self.allegati = []
        self.pila = []
        self.art = None
        self.comma = None
        self.lettera = None
        self.allegato = None
        self.preambolo = None
        self.commi_impliciti = 0
        self.interno = {"provenienza": {}, "dubbi": [], "apparato": {}, "testo_fonte": {}}
        self.struttura_allegati = True
        self.sorgente_consumata = []
        self._usati = set()
        self._contatore_uid = 0
        self.novella = None
        self._commi_da_num = set()
        self._ultimo = None
        self._attesa = None
        self._padre_ultimo = None
        self._padre_attesa = None
        self._rx_novelle = None

    def _libero(self, padre, tipo, num) -> bool:
        chiave = (padre["_uid"] if padre is not None else None, tipo, str(num))
        if chiave in self._usati:
            return False
        self._usati.add(chiave)
        return True

    def _come_paragrafo(self, tipo, num, etichetta, rubrica, testo, prov, padre=None):
        self.dubbio(str(prov), "%s %s ripetuto o fuori posto: reso come paragrafo" % (tipo, num))
        t = " ".join(x for x in (etichetta, rubrica, testo) if x)
        return self.paragrafo(t, prov=prov, padre=padre) if t else None

    def _nodo(self, tipo, num=None, etichetta=None, rubrica=None, testo=None, prov=None, **altri):
        self._contatore_uid += 1
        n = {"tipo": tipo, "num": num, "figli": [], "_uid": self._contatore_uid}
        if etichetta is not None:
            n["etichetta"] = etichetta
        if rubrica is not None:
            n["rubrica"] = rubrica
        if testo is not None:
            n["testo"] = testo
        n.update(altri)
        n["_prov"] = prov
        for s in (etichetta, rubrica, testo):
            if s:
                self.sorgente_consumata.append(s)
        return n

    def _contenitore_corrente(self):
        if self.allegato is not None:
            return self.allegato
        return self.pila[-1] if self.pila else None

    def _aggancia(self, nodo, padre):
        (padre["figli"] if padre is not None else self.radice).append(nodo)

    def apri_contenitore(self, tipo, num, etichetta=None, rubrica=None, prov=None):
        self.chiudi_articolo()
        while self.pila and RANGO[self.pila[-1]["tipo"]] >= RANGO[tipo]:
            self.pila.pop()
        padre = self.pila[-1] if self.pila else (self.allegato if self.allegato is not None else None)
        if not self._libero(padre, tipo, num):
            return self._come_paragrafo(tipo, num, etichetta, rubrica, None, prov, padre=padre)
        n = self._nodo(tipo, num, etichetta, rubrica, prov=prov)
        self._aggancia(n, padre)
        self.pila.append(n)
        return n

    def aggiungi_rubrica_contenitore(self, testo):
        if self.pila and testo:
            n = self.pila[-1]
            n["rubrica"] = ((n.get("rubrica") or "") + " " + testo).strip()
            self.sorgente_consumata.append(testo)

    def apri_articolo(self, num, etichetta=None, rubrica=None, vigenza=None, prov=None):
        if not self._libero(self.allegato, "articolo", num):
            self.chiudi_articolo()
            return self._come_paragrafo("articolo", num, etichetta, rubrica, None, prov)
        self.chiudi_articolo()
        n = self._nodo("articolo", num, etichetta, rubrica, prov=prov)
        n["vigenza"] = vigenza or {"stato": "vigente", "data_testo": None, "abrogato_da": None}
        self._aggancia(n, self._contenitore_corrente())
        self.art = n
        self.commi_impliciti = 0
        return n

    def chiudi_articolo(self):
        self._fine_novelle()
        self.art = self.comma = self.lettera = None

    def _regole_novelle(self):
        if self._rx_novelle is None:
            self._rx_novelle = self._compila_novelle()
        return self._rx_novelle

    @staticmethod
    def _compila_novelle():
        c = carica()["novelle"]
        ap, ch = "".join(c["aperture"]), "".join(c["chiusure"])
        intro = "(?:%s)" % "|".join(c["introduttori"])
        return (
            re.compile(r"%s[^%s\n]{0,%d}?([%s])" % (intro, re.escape(ap + ch), c["distanza"], re.escape(ap))),
            re.compile(r"%s[^%s\n]{0,%d}$" % (intro, re.escape(ap + ch), c["distanza"])),
            ap,
            ch,
        )

    @staticmethod
    def _scorri(t: str, k: int, prof: int, ap: str, ch: str):
        while k < len(t):
            c = t[k]
            inizio = k == 0 or t[k - 1] == "\n"
            dritta = c in ap and c in ch
            dopo = t[k + 1] if k + 1 < len(t) else ""
            apre = c in ap and (
                not dritta
                or ((inizio or t[k - 1] in " \t([") and dopo != "" and not dopo.isspace() and dopo not in ".,;:)]")
            )
            resto = t[k + 1 :].split("\n", 1)[0].strip(" \t")
            chiude = (
                c in ch
                and not apre
                and (
                    not dritta
                    or dopo in ("", "\n")
                    or dopo in ".,;:)]"
                    or (not inizio and not t[k - 1].isspace() and dopo.isspace())
                    or (not inizio and not t[k - 1].isspace() and dopo != "" and dopo in ch)
                    or (not inizio and t[k - 1] in " \t" and dopo in " \t" and (resto == "" or resto[0] in ".,;:)]"))
                )
            )
            if apre and not inizio:
                prof += 1
            elif chiude:
                if prof == 0:
                    return k + 1, 0
                prof -= 1
            k += 1
        return None, prof

    def _guarda_ultimo(self, prov=None):
        n, self._ultimo = self._ultimo, None
        if n is None or not n.get("testo"):
            return
        cont = self._contenitore_della_novella(n, self._padre_ultimo)
        rx, rx_fine, ap, ch = self._regole_novelle()
        t, k = n["testo"], 0
        while True:
            m = rx.search(t, k)
            if m is None:
                break
            fine, prof = self._scorri(t, m.end(1), 0, ap, ch)
            if fine is not None:
                if not self._strutturale(t, k, m):
                    k = fine
                    continue
                p = m.start(1)
                coda = re.match(r"[\s.,;:]*", t[fine:]).group(0)
                dopo = t[fine + len(coda) :].strip()
                n["testo"] = t[:p].rstrip() or None
                nov = {
                    "tipo": "novella",
                    "num": None,
                    "figli": [],
                    "testo": (t[p:fine] + coda).strip(),
                    "_prov": n.get("_prov"),
                    "_uid": None,
                    "_dubbi": [],
                    "_in_linea": True,
                }
                cont["figli"].append(nov)
                if dopo:
                    self._contatore_uid += 1
                    par = {
                        "tipo": "paragrafo",
                        "num": None,
                        "figli": [],
                        "testo": dopo,
                        "_prov": n.get("_prov"),
                        "_uid": self._contatore_uid,
                    }
                    cont["figli"].append(par)
                    self.dubbio(
                        str(n.get("_prov")),
                        "testo dopo una novella chiusa nella stessa partizione: "
                        "paragrafo dopo la novella («%s»)" % dopo[:60],
                    )
                    self._ultimo = par
                    self._padre_ultimo = cont
                    self._guarda_ultimo(prov)
                return
            p = m.start(1)
            n["testo"] = t[:p].rstrip() or None
            nov = {
                "tipo": "novella",
                "num": None,
                "figli": [],
                "testo": t[p:],
                "_prov": n.get("_prov"),
                "_uid": None,
                "_in_linea": False,
            }
            cont["figli"].append(nov)
            self.novella = {
                "nodo": nov,
                "pos": len(nov["testo"]),
                "prof": prof,
                "dubbi": [],
                "padre": cont,
                "origine": n,
                "staccata": True,
                "frase": n["testo"] or "",
            }
            return
        if rx_fine.search(t[k:]):
            self._attesa = n
            self._padre_attesa = cont

    def _contenitore_della_novella(self, n, padre_del_paragrafo):
        if n.get("tipo") != "paragrafo":
            return n
        return padre_del_paragrafo if padre_del_paragrafo is not None else {"figli": self.radice}

    @staticmethod
    def _strutturale(t, k, m) -> bool:
        c = carica()["novelle"]
        frase = t[max(k, t.rfind(";", 0, m.start()) + 1) : m.start(1)]
        if re.match(c["etichetta_strutturale"], t[m.end(1) :]):
            return not re.search(c["introduttore_di_parole_con_etichetta"], frase)
        return (
            bool(re.search(c["introduttore_strutturale"], frase))
            and not re.search(c["introduttore_di_parole"], frase)
            and not re.search("[%s]" % re.escape("".join(c["aperture"])), frase)
        )

    def _in_novella(self, etichetta, testo, prov, evento=None):
        self._guarda_ultimo(prov)
        self._chiusura_novella()
        riga = " ".join(x for x in (etichetta, testo) if x).strip()
        if not riga:
            return None
        _, _, ap, ch = self._regole_novelle()
        if self.novella is not None and etichetta:
            self._chiusura_dichiarata(self.novella, prov)
        if self.novella is not None:
            nv = self.novella
            if evento is not None:
                cand = self._candidato_confine(evento, nv)
                if cand is not None and nv.get("confine") is None:
                    nv["confine"] = {
                        "lunghezza": len(nv["nodo"]["testo"]),
                        "dove": str(prov),
                        "etichetta": etichetta,
                        "tipo": cand,
                        "con_comma": False,
                        "eventi": [],
                        "righe": [],
                    }
                if cand == "comma" and nv.get("confine") is not None:
                    if not nv["confine"]["con_comma"]:
                        nv["confine"]["lunghezza_k1"] = len(nv["nodo"]["testo"])
                    nv["confine"]["con_comma"] = True
                if nv.get("confine") is not None:
                    nv["confine"]["eventi"].append(evento)
                    nv["confine"]["righe"].append(riga)
            nv["nodo"]["testo"] += "\n" + riga
            self.sorgente_consumata.append(riga)
            self._chiusura_novella()
            return nv["nodo"]
        att, self._attesa = self._attesa, None
        cont_att = self._contenitore_della_novella(att, self._padre_attesa) if att is not None else None
        if att is not None and riga[0] in ap:
            nov = {
                "tipo": "novella",
                "num": None,
                "figli": [],
                "testo": riga,
                "_prov": prov,
                "_uid": None,
                "_in_linea": False,
            }
            cont_att["figli"].append(nov)
            self.sorgente_consumata.append(riga)
            self.novella = {
                "nodo": nov,
                "pos": 1,
                "prof": 0,
                "dubbi": [],
                "padre": cont_att,
                "staccata": False,
                "frase": att.get("testo") or "",
            }
            self._chiusura_novella()
            return nov
        return None

    def _chiusura_dichiarata(self, nv, prov):
        art = (self.art or {}).get("num")
        padre = (self.comma or {}).get("num")
        testo = nv["nodo"].get("testo") or ""
        for d in carica()["novelle"].get("chiusure_dichiarate") or []:
            if (
                stesso_atto(d["atto"], self.atto_id)
                and str(d["articolo"]) == str(art)
                and str(d["comma"]) == str(padre)
                and _senza_spazi(testo).endswith(_senza_spazi(d["fine"]))
            ):
                nv["nodo"]["_dubbi"] = nv["dubbi"]
                self.novella = None
                self.interno["dubbi"].append(
                    {
                        "dove": str(prov),
                        "cosa": "novella chiusa da una correzione dichiarata "
                        "(configs novelle.chiusure_dichiarate): la fonte non ha la virgoletta di "
                        "chiusura; motivo: %s; prova: %s" % (d["motivo"], d["prova"]),
                    }
                )
                return True
        return False

    def _chiusura_novella(self):
        nv = self.novella
        if nv is None:
            return
        _, _, ap, ch = self._regole_novelle()
        t = nv["nodo"]["testo"]
        fine, nv["prof"] = self._scorri(t, nv["pos"], nv["prof"], ap, ch)
        nv["pos"] = len(t)
        if fine is None:
            return
        resto = t[fine:]
        if not re.fullmatch(r"[\s.,;:)\]%s]*" % re.escape(ch), resto):
            nv["dubbi"].append("testo dopo la chiusura della novella, lasciato nella novella: «%s»" % resto[:60])
        nv["nodo"]["_dubbi"] = nv["dubbi"]
        self.novella = None

    def confine(self, dove):
        self._guarda_ultimo()
        self._chiusura_novella()
        self._attesa = None
        if self.novella is not None:
            nv, self.novella = self.novella, None
            nv["nodo"]["_dubbi"] = nv["dubbi"]
            self.interno["dubbi"].append(
                {
                    "dove": dove,
                    "cosa": "novella senza la chiusura delle virgolette prima "
                    "della partizione numerata che segue nella fonte: chiusa lì",
                }
            )

    def _fine_novelle(self):
        self._guarda_ultimo()
        self._chiusura_novella()
        self._attesa = None
        nv, self.novella = self.novella, None
        if nv is None:
            return
        nov, padre = nv["nodo"], nv["padre"]
        if "\n" in nov["testo"] and nv.get("confine") is not None and nv["confine"]["con_comma"]:
            if not self._novella_articolo(nv):
                if not nv["frase"].strip():
                    self.dubbio(
                        nv["confine"]["dove"],
                        "novella senza frase introduttiva nel testo: la prova A3 (articolo intero "
                        "dalla frase) non e valutabile, vale solo l'esame del testo citato",
                    )
                self._chiudi_al_confine(nv)
                return
        if "\n" in nov["testo"]:
            raise ValueError("novella non chiusa alla fine della partizione: «%s»" % nov["testo"][:80])
        padre["figli"].remove(nov)
        if nv["staccata"]:
            origine = nv.get("origine") or padre
            origine["testo"] = " ".join(x for x in (origine.get("testo"), nov["testo"]) if x)
        else:
            nov["tipo"] = "paragrafo"
            padre["figli"].append(nov)
        self.dubbio(
            str(nov["_prov"]),
            "virgolette aperte e non chiuse nella fonte, dentro una riga: "
            "testo lasciato nella partizione («%s»)" % nov["testo"][:60],
        )

    def _candidato_confine(self, evento, nv):
        metodo, args = evento
        if self.art is None or self.comma is None or self.comma.get("num") is None:
            return None
        num = args[0]
        if metodo == "comma_":
            if not (
                num is not None
                and id(self.comma) in self._commi_da_num
                and successivo("comma", str(self.comma["num"]), str(num))
            ):
                return None
            cand = "comma"
        elif metodo == "lettera_":
            if not (
                num is not None
                and self.lettera is not None
                and self.lettera.get("num") is not None
                and lettera_successiva(str(self.lettera["num"]), str(num))
            ):
                return None
            cand = "lettera"
        else:
            return None
        return cand

    def _novella_articolo(self, nv) -> bool:
        c = carica()["novelle"]
        _, _, ap, _ = self._regole_novelle()
        t = nv["nodo"]["testo"][: nv["confine"]["lunghezza_k1"]]
        testa = t.lstrip(ap + " \t\n")
        if re.match(c["apertura_composta"], testa) or re.match(c["articolo_senza_art"], testa):
            return True
        if self._articolo_annidato(t, c):
            return True
        frase = nv["frase"].rsplit(";", 1)[-1]
        return any(re.search(rx, frase) for rx in c["introduttore_articolo_intero"])

    @staticmethod
    def _articolo_annidato(t, c) -> bool:
        ap, ch = "".join(c["aperture"]), "".join(c["chiusure"])
        for m in re.finditer("[%s]" % re.escape(ap), t):
            if m.start() == 0:
                continue
            pre = t[: m.start()]
            taglio = max([pre.rfind(";")] + [pre.rfind(x) for x in ap + ch])
            frase = pre[taglio + 1 :]
            if not re.search(c["annidata_introduzione"], frase) or re.search(c["introduttore_di_parole"], frase):
                continue
            testa = t[m.end() :].lstrip(" \t\n")
            if re.match(c["apertura_composta"], testa) or re.match(c["articolo_senza_art"], testa):
                return True
        return False

    def _chiudi_al_confine(self, nv):
        c = nv["confine"]
        nov = nv["nodo"]
        nov["testo"] = nov["testo"][: c["lunghezza"]].rstrip("\n")
        for r in reversed(c["righe"]):
            if self.sorgente_consumata and self.sorgente_consumata[-1] == r:
                self.sorgente_consumata.pop()
            else:
                raise ValueError("chiusura al confine: la riga «%s» non e l'ultima consumata" % r[:40])
        nov["_dubbi"] = nv["dubbi"]
        self.interno["dubbi"].append(
            {
                "dove": c["dove"],
                "cosa": "novella senza la chiusura delle virgolette fino alla fine "
                "della partizione: chiusa prima del %s «%s» che segue nella stessa fonte, scritto "
                "come riga (N1, correzione 1, lettura testuale)" % (c["tipo"], c["etichetta"] or ""),
            }
        )
        self.interno.setdefault("novelle_chiuse_al_confine", []).append(
            {"dove": c["dove"], "comma": c["etichetta"], "righe_dopo": len(c["righe"])}
        )
        self._ultimo = None
        self._attesa = None
        for metodo, args in c["eventi"]:
            if metodo == "paragrafo":
                getattr(self, metodo)(args[0], prov=args[1])
            else:
                getattr(self, metodo)(*args)
        self._fine_novelle()

    def comma_(self, num=None, etichetta=None, testo=None, prov=None, vigenza=None, da_num=False):
        nov = self._in_novella(etichetta, testo, prov, ("comma_", (num, etichetta, testo, prov, vigenza, da_num)))
        if nov is not None:
            return nov
        if self.art is None:
            return self._come_paragrafo("comma", num, etichetta, None, testo, prov) if testo or etichetta else None
        if num is None:
            self.commi_impliciti += 1
            num = str(self.commi_impliciti)
        if not self._libero(self.art, "comma", num):
            return self._come_paragrafo("comma", num, etichetta, None, testo, prov, padre=self.comma or self.art)
        n = self._nodo("comma", num, etichetta, testo=testo, prov=prov)
        if vigenza:
            n["vigenza"] = vigenza
        if da_num:
            self._commi_da_num.add(id(n))
        self.art["figli"].append(n)
        self.comma, self.lettera = n, None
        self._ultimo = n
        return n

    def lettera_(self, num, etichetta=None, testo=None, prov=None):
        nov = self._in_novella(etichetta, testo, prov, ("lettera_", (num, etichetta, testo, prov)))
        if nov is not None:
            return nov
        padre = self.comma or self.art
        if padre is None:
            return self._come_paragrafo("lettera", num, etichetta, None, testo, prov)
        if not self._libero(padre, "lettera", num):
            return self._come_paragrafo("lettera", num, etichetta, None, testo, prov, padre=self.lettera or padre)
        n = self._nodo("lettera", num, etichetta, testo=testo, prov=prov)
        padre["figli"].append(n)
        self.lettera = n
        self._ultimo = n
        return n

    def numero_(self, num, etichetta=None, testo=None, prov=None):
        nov = self._in_novella(etichetta, testo, prov, ("numero_", (num, etichetta, testo, prov)))
        if nov is not None:
            return nov
        padre = self.lettera or self.comma or self.art
        if padre is None:
            return self._come_paragrafo("numero", num, etichetta, None, testo, prov)
        if not self._libero(padre, "numero", num):
            return self._come_paragrafo("numero", num, etichetta, None, testo, prov, padre=padre)
        n = self._nodo("numero", num, etichetta, testo=testo, prov=prov)
        padre["figli"].append(n)
        self._ultimo = n
        return n

    def _foglia_padre(self):
        return self.lettera or self.comma or self.art or self.preambolo or self._contenitore_corrente()

    def paragrafo(self, testo, prov=None, padre=None):
        if testo is None or re.match(carica()["testo_vuoto"], testo):
            return None
        nov = self._in_novella(None, testo, prov, ("paragrafo", (testo, prov)))
        if nov is not None:
            return nov
        n = self._nodo("paragrafo", testo=testo, prov=prov)
        cont = padre if padre is not None else self._foglia_padre()
        self._aggancia(n, cont)
        self._ultimo = n
        self._padre_ultimo = cont
        return n

    def tabella(self, celle, prov=None, padre=None):
        n = {"tipo": "tabella", "num": None, "figli": [], "celle": celle, "_prov": prov}
        self.sorgente_consumata += [c for r in celle for c in r if c]
        self._aggancia(n, padre if padre is not None else self._foglia_padre())
        return n

    def figura(self, didascalia, prov=None, padre=None):
        n = {"tipo": "figura", "num": None, "figli": [], "didascalia": didascalia, "file": None, "_prov": prov}
        self._aggancia(n, padre if padre is not None else self._foglia_padre())
        return n

    def apri_preambolo(self, prov=None):
        self._contatore_uid += 1
        self.preambolo = {"tipo": "preambolo", "num": "1", "figli": [], "_prov": prov, "_uid": self._contatore_uid}
        self.radice.append(self.preambolo)
        return self.preambolo

    def chiudi_preambolo(self):
        self.preambolo = None

    def apri_sommario(self, num, prov=None):
        self._contatore_uid += 1
        n = {"tipo": "sommario", "num": str(num), "figli": [], "_prov": prov, "_uid": self._contatore_uid}
        self.radice.append(n)
        return n

    def apri_allegato(self, num, etichetta=None, rubrica=None, vigenza=None, prov=None):
        if num is not None and not self._libero(None, "allegato", num):
            return self._come_paragrafo("allegato", num, etichetta, rubrica, None, prov)
        self.chiudi_articolo()
        self.pila = []
        n = self._nodo("allegato", num, etichetta, rubrica, prov=prov)
        n["vigenza"] = vigenza or {"stato": "vigente", "data_testo": None, "abrogato_da": None}
        self.allegati.append(n)
        self.allegato = n
        return n

    def chiudi_fuori_articoli(self):
        self.chiudi_articolo()
        self.pila = []
        self.allegato = None
        self.preambolo = None

    def scarta(self, dove, testo, motivo, dettaglio, file=None, sha256=None):
        registra_scarto(self.interno, self.atto_id, dove, testo, motivo, dettaglio, file, sha256)

    def sposta(self, dove, testo, motivo):
        registra_spostamento(self.interno, self.atto_id, dove, testo, motivo)

    def _riunisci_rinvii_spezzati(self):
        rx = re.compile(carica()["struttura"]["rinvio_aperto"])
        riuniti = []

        def visita(nodi):
            k = 1
            while k < len(nodi):
                p, c = nodi[k - 1], nodi[k]
                if (
                    p["tipo"] in ("lettera", "numero")
                    and p["tipo"] == c["tipo"]
                    and not p["figli"]
                    and not c["figli"]
                    and p.get("testo")
                    and c.get("testo")
                    and c.get("etichetta")
                    and rx.search(p["testo"])
                ):
                    m = re.search(r";\s*" + re.escape(c["etichetta"]) + r"\s+", c["testo"])
                    ultima = not any(n["tipo"] == c["tipo"] for n in nodi[k + 1 :])
                    if m is not None:
                        prima = c["testo"][: m.start() + 1]
                        riuniti.append(
                            {"_nodo": p, "_seguente": c, "etichetta": c["etichetta"], "testo_spostato": prima}
                        )
                        p["testo"] = p["testo"].rstrip() + " " + c["etichetta"] + " " + prima.strip()
                        c["testo"] = c["testo"][m.end() :].strip()
                    elif ultima:
                        riuniti.append(
                            {"_nodo": p, "_seguente": None, "etichetta": c["etichetta"], "testo_spostato": c["testo"]}
                        )
                        p["testo"] = p["testo"].rstrip() + " " + c["etichetta"] + " " + c["testo"].strip()
                        self.dubbio(
                            "%s %s %s" % (c["tipo"], c["etichetta"], c.get("_prov")),
                            "ultima voce della serie unita alla voce prima: la sua etichetta continua il "
                            "rinvio aperto («%s»)" % p["testo"][-60:],
                        )
                        nodi.pop(k)
                        continue
                    else:
                        self.dubbio(
                            "%s %s %s" % (c["tipo"], c["etichetta"], c.get("_prov")),
                            "rinvio aperto in coda alla voce prima, ma «; %s» non c'è nel testo: voci "
                            "lasciate come nella fonte" % c["etichetta"],
                        )
                k += 1
            for n in nodi:
                visita(n["figli"])

        visita(self.radice)
        visita(self.allegati)
        self._rinvii_riuniti = riuniti

    def _separa_voci_incollate(self, radici=None):
        c = carica()["struttura"]["voce_incollata"]
        alfabeto, suffissi = carica()["alfabeto_giuridico"], carica()["suffissi_latini"]
        separate = []

        def successive(num):
            m = re.fullmatch(r"([a-z]|\d+)(?:-([a-z]+))?", num)
            if m is None:
                return []
            base, suff = m.groups()
            out = []
            if suff is None:
                out.append("%s-%s" % (base, suffissi[0]))
            elif suff in suffissi and suffissi.index(suff) + 1 < len(suffissi):
                out.append("%s-%s" % (base, suffissi[suffissi.index(suff) + 1]))
            if base.isdigit():
                out.append(str(int(base) + 1))
            elif base in alfabeto and alfabeto.index(base) + 1 < len(alfabeto):
                out.append(alfabeto[alfabeto.index(base) + 1])
            return out

        def visita(nodi):
            k = 0
            while k < len(nodi):
                n = nodi[k]
                if (
                    n["tipo"] in ("lettera", "numero")
                    and all(f["tipo"] == "paragrafo" for f in n["figli"])
                    and n.get("testo")
                ):
                    esistenti = {x.get("num") for x in nodi if x["tipo"] == n["tipo"]}
                    trovate = [
                        m
                        for s in successive(n["num"])
                        if s not in esistenti
                        for m in [re.search(c["prima"] + "(" + re.escape(s) + ")" + c["dopo"], n["testo"])]
                        if m is not None
                        and n["testo"][m.end() :].strip()
                        and not re.match(c["etichetta_in_testa"], n["testo"][m.end() :].strip())
                    ]
                    if trovate:
                        m = min(trovate, key=lambda m: m.start())
                        prima = n["testo"]
                        self._contatore_uid += 1
                        nuovo = {
                            "tipo": n["tipo"],
                            "num": m.group(1),
                            "figli": [],
                            "_uid": self._contatore_uid,
                            "etichetta": m.group(1) + ")",
                            "testo": prima[m.end() :].strip(),
                            "_prov": n["_prov"],
                        }
                        n["testo"] = prima[: m.start()].rstrip() + ";"
                        nuovo["figli"], n["figli"] = n["figli"], []
                        tolto = prima[m.end(1) + 1 : m.end()].strip()
                        if tolto:
                            nuovo["_testo_fonte"] = tolto + " " + nuovo["testo"]
                        separate.append(
                            {
                                "_nodo": n,
                                "_nuovo": nuovo,
                                "etichetta": nuovo["etichetta"],
                                "separatore": prima[m.start() : m.end()],
                                "testo_fonte": prima,
                            }
                        )
                        self.dubbio(
                            "%s %s %s" % (n["tipo"], n.get("etichetta"), n.get("_prov")),
                            "la voce contiene la voce successiva «%s» (%s): separata"
                            % (nuovo["etichetta"], prima[max(0, m.start() - 30) : m.end() + 30]),
                        )
                        nodi.insert(k + 1, nuovo)
                k += 1
            for n in nodi:
                visita(n["figli"])

        for r in radici if radici is not None else (self.radice, self.allegati):
            visita(r)
        self._voci_separate = (self._voci_separate if radici is not None else []) + separate

    def _unisci_paragrafi_spezzati(self):
        c = carica()["paragrafi_spezzati"]
        forzate = [f for f in c["unioni_forzate"] if stesso_atto(f["atto"], self.atto_id)]
        uniti, non_uniti = [], Counter()
        rx_chiude, rx_etich = re.compile(c["chiude"]), re.compile(c["etichetta"])
        rx_rinvio, rx_numero = re.compile(c["rinvio_troncato"]), re.compile(c["numero_del_rinvio"])

        def spezzato(pt, t):
            if rx_rinvio.search(pt) and rx_numero.match(t):
                return "rinvio"
            return bool(
                re.match(c["inizio"], t) and not rx_etich.match(t) and not rx_chiude.search(normalizza_accenti(pt)[0])
            )

        def maiuscolo(s):
            lettere = [x for x in s if x.isalpha()]
            return len(lettere) >= 2 and sum(x.isupper() for x in lettere) >= c["quota_maiuscolo"] * len(lettere)

        def eccezione(p, n, in_pre):
            pt, nt = p["testo"], n["testo"]
            if n.get("etichetta_generata"):
                return "voce nuova di un elenco di Word"
            if (
                (in_pre and (re.fullmatch(c["preambolo_seguito"], nt.strip()) or maiuscolo(pt)))
                or re.match(c["ministro"], nt)
                or c["firma"] in pt
            ):
                return "ministri, concerto, firme"
            if re.fullmatch(c["formule_dispositivo"], pt.strip()):
                return "formula del dispositivo"
            if re.fullmatch(r"\d+", pt.strip()):
                return "testo prima fatto solo di un numero"
            if len(pt.strip()) <= c["voce_breve"] and len(nt.strip()) <= c["voce_breve"]:
                return "pezzi brevi di uno schema o di un modulo"
            if re.search(c["campo_modulo"], nt) or re.match(c["voce_modulo"], nt):
                return "voce di un modulo"
            if maiuscolo(pt):
                return "titolo in maiuscolo seguito dal sottotitolo"
            if pt.rstrip().endswith(nt.strip()):
                return "il paragrafo ripete la fine del testo prima"
            if re.match(c["etichetta_con_numero"], nt):
                return "voce con etichetta («b 2)»)"
            return None

        def forzata(p, n):
            for f in forzate:
                if p["testo"].rstrip().endswith(f["prima"]) and n["testo"].startswith(f["dopo"]):
                    return f
            return None

        def visita(nodi, padre, unita, in_pre):
            for n in list(nodi):
                u = n if n["tipo"] in ("articolo", "allegato") else unita
                yield n, nodi, u, in_pre or n["tipo"] == "preambolo"
                yield from visita(n["figli"], n, u, in_pre or n["tipo"] == "preambolo")

        for radice in (self.radice, self.allegati):
            for n, _, _, in_pre in list(visita(radice, None, None, False)):
                if n["tipo"] != "novella" or "\n" not in (n.get("testo") or ""):
                    continue
                righe = n["testo"].split("\n")
                tenute = [righe[0]]
                for r in righe[1:]:
                    p = tenute[-1]
                    t, pt = r.strip(), p.strip()
                    sp = spezzato(pt, t) if t and pt else False
                    if sp and eccezione({"testo": p}, {"testo": r}, in_pre) is None:
                        sep = "" if re.search(r"\w-$", pt) else " "
                        tenute[-1] = p.rstrip() + sep + t
                        uniti.append({"_nodo": n, "unito": n.get("_prov"), "testo_unito": t[:80], "novella": True})
                        if sp == "rinvio":
                            uniti[-1]["rinvio_troncato"] = True
                    else:
                        if sp == "rinvio" or (
                            t and pt and re.match(c["inizio"], t) and not rx_chiude.search(normalizza_accenti(pt)[0])
                        ):
                            non_uniti[eccezione({"testo": p}, {"testo": r}, in_pre) or "etichetta"] += 1
                        tenute.append(r)
                n["testo"] = "\n".join(tenute)

        for radice in (self.radice, self.allegati):
            prec, unita_prec, togliere = None, None, None
            for n, fratelli, unita, in_pre in list(visita(radice, None, None, False)):
                if unita is not unita_prec:
                    prec, togliere = None, None
                unita_prec = unita
                if n["tipo"] in ("tabella", "figura", "novella"):
                    prec, togliere = None, None
                    continue
                t = n.get("testo")
                if not t:
                    continue
                sp = spezzato(prec["testo"], t) if prec is not None else False
                if n["tipo"] == "paragrafo" and prec is not None and not n["figli"] and sp:
                    f = forzata(prec, n) if togliere is None else forzata(togliere[0], n)
                    motivo = None if f else eccezione(prec, n, in_pre)
                    if togliere is not None and f is None:
                        togliere = None
                    if motivo is None:
                        if togliere is not None:
                            p0, mezzo, fr_m = togliere
                            fr_m.remove(mezzo)
                            uniti.append(
                                {"_nodo": p0, "unito": n["_prov"], "testo_unito": t[:80], "tolto": mezzo["testo"]}
                            )
                            p0["_testo_fonte"] = p0.get("_testo_fonte", p0["testo"]).rstrip() + " " + mezzo["testo"]
                            prec, togliere = p0, None
                        else:
                            uniti.append({"_nodo": prec, "unito": n["_prov"], "testo_unito": t[:80]})
                        if sp == "rinvio":
                            uniti[-1]["rinvio_troncato"] = True
                        if n.get("etichetta_generata"):
                            uniti[-1]["etichetta_generata_tolta"] = n["etichetta_generata"]
                        sep = "" if re.search(r"\w-$", prec["testo"]) else " "
                        if "_testo_fonte" in prec:
                            prec["_testo_fonte"] = prec["_testo_fonte"].rstrip() + sep + t
                        prec["testo"] = prec["testo"].rstrip() + sep + t
                        fratelli.remove(n)
                        continue
                    non_uniti[motivo] += 1
                elif (
                    prec is not None
                    and n["tipo"] == "paragrafo"
                    and not n["figli"]
                    and any(
                        t.strip() == f.get("togli") and prec["testo"].rstrip().endswith(f["prima"]) for f in forzate
                    )
                ):
                    togliere = (prec, n, fratelli)
                    continue
                prec = n
        self.interno["paragrafi_uniti"] = uniti
        self.interno["paragrafi_non_uniti"] = dict(non_uniti)

    def _forma_della_fonte(self):
        from parser.schema import norm_num

        voci = [d for d in carica()["forma_della_fonte"] if stesso_atto(d["atto"], self.atto_id)]
        if not voci:
            return
        out = []
        for d in voci:
            al = [
                a
                for a in self.allegati
                if a["tipo"] == "allegato"
                and norm_num("allegato", str(a["num"])) == norm_num("allegato", str(d["allegato"]))
            ]
            trovati = []

            def w(n):
                if n["tipo"] == d["tipo"] and n["num"] == d["num"] and (n.get("testo") or "").startswith(d["inizio"]):
                    trovati.append(n)
                for f in n["figli"]:
                    w(f)

            for a in al:
                w(a)
            if len(trovati) != 1:
                raise ValueError(
                    "forma_della_fonte: %s, allegato %s, %s «%s» trovato %d volte"
                    % (self.atto_id, d["allegato"], d["tipo"], d["inizio"][:60], len(trovati))
                )
            out.append({"id": trovati[0]["id"], "controllo": d["controllo"], "prova": d["prova"]})
        self.interno["forma_della_fonte"] = out

    def dubbio(self, dove, cosa):
        if self.novella is not None:
            self.novella["dubbi"].append({"dove": dove, "cosa": cosa})
            return
        self.interno["dubbi"].append({"dove": dove, "cosa": cosa})

    def _togli_testi_vuoti(self, nodi):
        for n in list(nodi):
            self._togli_testi_vuoti(n["figli"])
            t = n.get("testo")
            if t is None or str(t).strip():
                continue
            vuota = not (
                n["figli"]
                or n.get("etichetta")
                or n.get("rubrica")
                or n.get("celle")
                or n.get("file")
                or n.get("didascalia")
            )
            self.interno.setdefault("testi_vuoti_scartati", []).append(
                {
                    "tipo": n["tipo"],
                    "num": n.get("num"),
                    "etichetta": n.get("etichetta"),
                    "provenienza": str(n.get("_prov")),
                    "partizione_scartata": vuota,
                }
            )
            if vuota:
                nodi.remove(n)
            else:
                n["testo"] = None

    def documento(
        self, estremi: dict, sorgente: dict, perimetro: dict, tipo_documento="atto_normativo", pota_vuoti=False
    ) -> dict:
        self._fine_novelle()
        self._riunisci_rinvii_spezzati()
        self._separa_voci_incollate()
        self._unisci_paragrafi_spezzati()
        if self.struttura_allegati:
            from parser import punti_allegati

            for a in self.allegati:
                if a["tipo"] == "allegato":
                    punti_allegati.applica(a, self.atto_id, self.interno)
            self._separa_voci_incollate([self.allegati])
        if pota_vuoti:
            self.radice = _pota(self.radice)
        self._togli_testi_vuoti(self.radice)
        self._togli_testi_vuoti(self.allegati)
        self._id_usati = set()
        acc = {"sostituzioni": 0, "forme_escluse": Counter(), "simboli": 0, "spazi": 0}
        spezzate = [p for p in carica()["parole_spezzate_celle"] if stesso_atto(p["atto"], self.atto_id)]
        simboli = carica().get("caratteri_simboli") or {}

        def resa(s):
            nuovo, k = normalizza_accenti(s)
            nuovo, k_sp = spazi_punteggiatura(nuovo)
            acc["spazi"] += k_sp
            for a, b in simboli.items():
                if a in nuovo:
                    acc["simboli"] += nuovo.count(a)
                    nuovo = nuovo.replace(a, b)
            return nuovo, k

        prov = self.interno["provenienza"]

        def fissa(nodi, percorso, eid_sopra=None):
            conta = Counter()
            for n in nodi:
                if n["num"] is None:
                    conta[n["tipo"]] += 1
                    n["num"] = str(conta[n["tipo"]])
                p = percorso + [(n["tipo"], n["num"])]
                n["id"] = costruisci_id(self.atto_id, p)
                if n["id"] in self._id_usati:
                    base_num, k_dup = n["num"], 2
                    while True:
                        n["num"] = "%s~%d" % (base_num, k_dup)
                        p = percorso + [(n["tipo"], n["num"])]
                        n["id"] = costruisci_id(self.atto_id, p)
                        if n["id"] not in self._id_usati:
                            break
                        k_dup += 1
                    self.interno.setdefault("id_resi_unici", []).append(
                        {"id": n["id"], "tipo": n["tipo"], "num_fonte": base_num, "etichetta": n.get("etichetta")}
                    )
                    self.dubbio(
                        n["id"],
                        "id uguale a quello di un'altra partizione (%s %s): suffisso «-dup%d» (N1, correzione 3)"
                        % (n["tipo"], base_num, k_dup),
                    )
                self._id_usati.add(n["id"])
                orig = {}
                for campo in ("rubrica", "testo"):
                    if n.get(campo):
                        nuovo, k = resa(n[campo])
                        acc["forme_escluse"].update(forme_escluse(n[campo]))
                        if nuovo != n[campo]:
                            orig[campo] = n[campo]
                            n[campo] = nuovo
                            acc["sostituzioni"] += k
                if n.get("celle"):
                    celle_n, k_tot = [], 0
                    for riga in n["celle"]:
                        r2 = []
                        for c in riga:
                            nuovo, k = resa(c)
                            for ps in spezzate:
                                if ps["cella"] in nuovo:
                                    nuovo = nuovo.replace(ps["cella"], ps["unita"])
                                    self.interno.setdefault("parole_unite", []).append(
                                        {"id": n["id"], "da": ps["cella"], "a": ps["unita"]}
                                    )
                            acc["forme_escluse"].update(forme_escluse(c))
                            r2.append(nuovo)
                            k_tot += k + (nuovo != c and not k)
                        celle_n.append(r2)
                    if k_tot:
                        orig["celle"] = n["celle"]
                        n["celle"] = celle_n
                        acc["sostituzioni"] += k_tot
                if "_testo_fonte" in n:
                    orig["testo"] = n.pop("_testo_fonte")
                if orig:
                    self.interno["testo_fonte"][n["id"]] = orig
                pv = n.get("_prov")
                if isinstance(pv, dict) and "eId" in pv and pv["eId"] is None and eid_sopra:
                    pv = dict(pv, eId=eid_sopra)
                if pv is not None:
                    prov[n["id"]] = pv
                if n["tipo"] == "novella":
                    self.interno.setdefault("novelle", []).append(
                        {
                            "id": n["id"],
                            "dubbi_di_lettura": n.pop("_dubbi", []),
                            "chiusa_nella_partizione": n.pop("_in_linea"),
                        }
                    )
                if "_dalla_gazzetta" in n:
                    self.interno.setdefault("correzioni_dalla_gazzetta", []).append(
                        dict(n.pop("_dalla_gazzetta"), id=n["id"])
                    )
                n.pop("_prov", None)
                n.pop("_uid", None)
                fissa(n["figli"], p, (pv.get("eId") if isinstance(pv, dict) else None) or eid_sopra)

        fissa(self.radice, [])
        fissa(self.allegati, [])
        if self._rinvii_riuniti:
            self.interno["rinvii_riuniti"] = [
                {
                    "id": r["_nodo"]["id"],
                    "seguente": r["_seguente"]["id"] if r["_seguente"] is not None else None,
                    "etichetta": r["etichetta"],
                    "testo_spostato": r["testo_spostato"],
                }
                for r in self._rinvii_riuniti
            ]
        if self._voci_separate:
            self.interno["voci_separate"] = [
                {
                    "id": r["_nodo"]["id"],
                    "nuova": r["_nuovo"]["id"],
                    "etichetta": r["etichetta"],
                    "separatore": r["separatore"],
                    "testo_fonte": r["testo_fonte"],
                }
                for r in self._voci_separate
            ]
        if self.struttura_allegati:
            self._forma_della_fonte()
        for u in self.interno["paragrafi_uniti"]:
            u["id"] = u.pop("_nodo")["id"]
            if "tolto" in u:
                self.scarta(
                    u["id"],
                    u["tolto"],
                    "materiale_edizione",
                    "numero di pagina in mezzo a un paragrafo spezzato, tolto con l'unione forzata di configs "
                    "paragrafi_spezzati.unioni_forzate",
                )
        if estremi.get("titolo"):
            nuovo, k = normalizza_accenti(estremi["titolo"])
            if k:
                self.interno["testo_fonte"]["estremi.titolo"] = {"titolo": estremi["titolo"]}
                estremi = dict(estremi, titolo=nuovo)
                acc["sostituzioni"] += k
        self.interno["accenti"] = {"sostituzioni": acc["sostituzioni"], "forme_escluse": dict(acc["forme_escluse"])}
        self.interno["spazi_punteggiatura"] = acc["spazi"]
        if acc["simboli"]:
            self.interno["caratteri_simboli"] = acc["simboli"]
            self.dubbio(
                "testo", "caratteri di un font di simboli resi con configs caratteri_simboli: %d" % acc["simboli"]
            )
        self.interno["testo_sorgente"] = "\n".join(self.sorgente_consumata)
        return {
            "id": self.atto_id,
            "schema": VERSIONE,
            "tipo_documento": tipo_documento,
            "estremi": estremi,
            "sorgente": sorgente,
            "perimetro": perimetro,
            "partizioni": self.radice,
            "allegati": self.allegati,
            "_interno": self.interno,
        }


def per_completezza(doc: dict) -> dict:
    import copy

    from parser.schema import itera

    d = copy.deepcopy(doc)
    for s in reversed((d.get("_interno") or {}).get("sostituzioni") or []):
        for n, _, _ in itera(d):
            if n["id"] == s["id"]:
                if s["tipo"] == "partizione":
                    n.clear()
                    n.update(copy.deepcopy(s["originale"]))
                else:
                    n.update(copy.deepcopy(s["originale"]))
                break
    fonte = (d.get("_interno") or {}).get("testo_fonte") or {}
    for n, _, _ in itera(d):
        if n.get("celle") and "celle" in (fonte.get(n["id"]) or {}):
            n["celle"] = fonte[n["id"]]["celle"]
    return d


def _pota(nodi):
    out = []
    for n in nodi:
        if n["tipo"] in ("libro", "parte", "titolo", "capo", "sezione"):
            n["figli"] = _pota(n["figli"])
            if not any(f["tipo"] not in ("paragrafo",) for f in n["figli"]):
                continue
        out.append(n)
    return out
