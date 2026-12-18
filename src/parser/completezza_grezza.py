"""Completeness check: every piece of text of the raw source must be found in the produced JSON."""

import bisect
import difflib
import hashlib
import io
import json
import os
import re
import sys
import unicodedata
import zipfile
from array import array

from lxml import etree


class PdfAssente(FileNotFoundError):
    pass


_PDF_ASSENTI: set = set()


def pdf_assente(f) -> None:
    if str(f) not in _PDF_ASSENTI:
        _PDF_ASSENTI.add(str(f))
        print("controllo sul PDF saltato, file assente: %s" % f, file=sys.stderr, flush=True)


_INVISIBILI = {"­", "￾", "​", "‌", "‍", "﻿", "⁠"}
_cache_norm = {}


def _norm_char(c):
    r = _cache_norm.get(c)
    if r is None:
        out = []
        for ch in unicodedata.normalize("NFKD", c):
            if unicodedata.combining(ch):
                continue
            if ch.isalnum():
                for x in ch.lower():
                    if x.isalnum() and not unicodedata.combining(x):
                        out.append(x)
        r = "".join(out)
        _cache_norm[c] = r
    return r


class Flusso:
    def __init__(self):
        self.chars = []
        self.n = 0
        self.seg = array("i")
        self.off = array("i")
        self.inizio_parola = bytearray()
        self.segmenti = []
        self._sep = True

    def confine(self):
        self._sep = True

    def aggiungi(self, testo, posizione, extra=None):
        if not testo:
            return
        si = len(self.segmenti)
        self.segmenti.append((testo, posizione, extra))
        for i, c in enumerate(testo):
            if c in _INVISIBILI:
                continue
            nc = _norm_char(c) if not ("a" <= c <= "z" or "0" <= c <= "9") else c
            if not nc:
                self._sep = True
                continue
            for x in nc:
                self.chars.append(x)
                self.seg.append(si)
                self.off.append(i)
                self.inizio_parola.append(1 if self._sep else 0)
                self._sep = False
                self.n += 1

    def testo(self):
        if not isinstance(self.chars, str):
            self.chars = "".join(self.chars)
        return self.chars

    def parole(self):
        t = self.testo()
        st = [i for i in range(self.n) if self.inizio_parola[i]]
        st.append(self.n)
        return [(st[k], st[k + 1]) for k in range(len(st) - 1)], t

    def posizione(self, i):
        return self.segmenti[self.seg[i]][1]

    def estratto(self, i, j, maxlen=120):
        s0, s1 = self.seg[i], self.seg[j - 1]
        pezzi = []
        for s in range(s0, s1 + 1):
            t = self.segmenti[s][0]
            a = self.off[i] if s == s0 else 0
            b = self.off[j - 1] + 1 if s == s1 else len(t)
            pezzi.append(t[a:b])
            if sum(len(p) for p in pezzi) > maxlen * 3:
                break
        e = " ".join(" ".join(pezzi).split())
        return e if len(e) <= maxlen else e[: maxlen - 1] + "…"


def _lis(coppie):
    if not coppie:
        return []
    code, dietro, idx = [], [None] * len(coppie), []
    for k, (a, b) in enumerate(coppie):
        p = bisect.bisect_left(code, b)
        if p == len(code):
            code.append(b)
            idx.append(k)
        else:
            code[p] = b
            idx[p] = k
        dietro[k] = idx[p - 1] if p > 0 else None
    out, k = [], idx[-1]
    while k is not None:
        out.append(coppie[k])
        k = dietro[k]
    return out[::-1]


def allinea(A, ta, B, tb, max_prodotto=8_000_000, min_blocco=3):
    TA = [A[s:e] for s, e in ta]
    TB = [B[s:e] for s, e in tb]
    ma = bytearray(len(A))
    mb = bytearray(len(B))
    b2a = array("i", [-1]) * len(B)
    tok_match = []
    buchi = []
    pila = [(0, len(TA), 0, len(TB))]
    while pila:
        a0, a1, b0, b1 = pila.pop()
        while a0 < a1 and b0 < b1 and TA[a0] == TB[b0]:
            tok_match.append((a0, b0))
            a0 += 1
            b0 += 1
        coda = []
        while a0 < a1 and b0 < b1 and TA[a1 - 1] == TB[b1 - 1]:
            a1 -= 1
            b1 -= 1
            coda.append((a1, b1))
        tok_match.extend(coda)
        if a0 == a1 or b0 == b1:
            if a0 < a1 or b0 < b1:
                buchi.append((a0, a1, b0, b1))
            continue
        ancore = None
        for k in (1, 2, 3, 5, 8):
            if a1 - a0 < k or b1 - b0 < k:
                break
            ca, cb = {}, {}
            for i in range(a0, a1 - k + 1):
                key = tuple(TA[i : i + k]) if k > 1 else TA[i]
                ca[key] = -1 if key in ca else i
            for j in range(b0, b1 - k + 1):
                key = tuple(TB[j : j + k]) if k > 1 else TB[j]
                cb[key] = -1 if key in cb else j
            cop = sorted((i, cb[key]) for key, i in ca.items() if i >= 0 and cb.get(key, -1) >= 0)
            if cop:
                ch = _lis(cop)
                buone, fa, fb = [], a0, b0
                for i, j in ch:
                    if i >= fa and j >= fb:
                        buone.append((i, j))
                        fa, fb = i + k, j + k
                if buone:
                    ancore = (k, buone)
                    break
        if not ancore:
            buchi.append((a0, a1, b0, b1))
            continue
        k, buone = ancore
        pa, pb = a0, b0
        for i, j in buone:
            pila.append((pa, i, pb, j))
            for d in range(k):
                tok_match.append((i + d, j + d))
            pa, pb = i + k, j + k
        pila.append((pa, a1, pb, b1))
    for i, j in tok_match:
        sa, ea = ta[i]
        sb, eb = tb[j]
        for d in range(ea - sa):
            ma[sa + d] = 1
            mb[sb + d] = 1
            b2a[sb + d] = sa + d
    troppo_grandi = 0
    for a0, a1, b0, b1 in buchi:
        if a0 >= a1 or b0 >= b1:
            continue
        sa, ea = ta[a0][0], ta[a1 - 1][1]
        sb, eb = tb[b0][0], tb[b1 - 1][1]
        ga, gb = A[sa:ea], B[sb:eb]
        if ga == gb:
            for d in range(len(ga)):
                ma[sa + d] = 1
                mb[sb + d] = 1
                b2a[sb + d] = sa + d
            continue
        if len(ga) * len(gb) > max_prodotto:
            troppo_grandi += len(ga)
            continue
        la, lb = len(ga), len(gb)
        soglia = min_blocco if (max(la, lb) <= 3 * min(la, lb) + 20) else 12
        sm = difflib.SequenceMatcher(None, ga, gb, autojunk=False)
        for x, y, L in sm.get_matching_blocks():
            if L >= soglia:
                for d in range(L):
                    ma[sa + x + d] = 1
                    mb[sb + y + d] = 1
                    b2a[sb + y + d] = sa + x + d
    return ma, mb, b2a, troppo_grandi


def filtra_isolati(ma, mb, b2a, min_run=12, min_intorno=20, coperto=None):
    tot = 0
    for _ in range(6):
        t = _filtra_isolati(ma, mb, b2a, min_run, min_intorno, coperto)
        tot += t
        if not t:
            break
    return tot


def _filtra_isolati(ma, mb, b2a, min_run=12, min_intorno=20, coperto=None):
    n = len(ma)
    pref = [0]
    for x in range(n):
        pref.append(pref[-1] + (0 if (ma[x] or (coperto is not None and coperto[x])) else 1))
    runs = []
    i = 0
    while i < n:
        if ma[i]:
            j = i
            while j < n and ma[j]:
                j += 1
            runs.append((i, j))
            i = j
        else:
            i += 1
    a2b = {}
    for jb in range(len(b2a)):
        if b2a[jb] >= 0:
            a2b[b2a[jb]] = jb
    tolti = 0
    for k, (s, e) in enumerate(runs):
        L = e - s
        if L >= min_run:
            continue
        p0 = runs[k - 1][1] if k > 0 else 0
        d1 = runs[k + 1][0] if k + 1 < len(runs) else n
        prima = pref[s] - pref[p0]
        dopo = pref[d1] - pref[e]
        if prima + dopo >= min_intorno:
            for x in range(s, e):
                ma[x] = 0
                jb = a2b.get(x)
                if jb is not None:
                    mb[jb] = 0
                    b2a[jb] = -1
            tolti += L
    return tolti


AKN_NOTE = {"authorialNote", "noteRef", "note", "meta"}
AKN_INLINE = {
    "ref",
    "mref",
    "rref",
    "ins",
    "del",
    "span",
    "i",
    "b",
    "u",
    "sup",
    "sub",
    "inline",
    "term",
    "def",
    "date",
    "abbr",
    "docDate",
    "docNumber",
    "docType",
    "docTitle",
    "docProponent",
    "docStatus",
    "mmod",
    "mod",
    "quotedText",
    "remark",
}
RE_ETICHETTA = re.compile(
    r"^\s*(\(?(?:[a-z]{1,2}(?:[-\s]?(?:bis|ter|quater|quinquies|sexies|septies|octies|novies|decies))?\))"
    r"|\(?\d{1,3}(?:[-\s]?(?:bis|ter|quater|quinquies|sexies|septies|octies))?[\)\.](?!\d)"
    r"|[ivxl]{1,6}\)"
    r"|[-–—•▪●‒·‣◦])(?=\s|$)",
    re.I,
)


def _ln(e):
    return etree.QName(e).localname if isinstance(e.tag, str) else None


def etichetta_norm(s):
    s = s.strip().lower().replace(" ", "")
    if s and s[0] in "-–—•▪●‒·‣◦":
        return "-"
    return s.lstrip("(")


class Grezzo(Flusso):
    formule_formex = None
    tabelle_formex = None
    area_corrente = -1
    pagine_geom = None
    aree_pdf = None

    def __init__(self):
        super().__init__()
        self.etichette = []
        self.edizione = bytearray()
        self.zone = []
        self.righe_inizio = [0]
        self.catena = []
        self.area = array("i")

    def confine(self):
        Flusso.confine(self)
        if self.righe_inizio[-1] != self.n:
            self.righe_inizio.append(self.n)

    fuori_corrente = 0
    file_corrente = 0
    fid_corrente = 0

    def apri_file(self, path):
        if not hasattr(self, "fonti_file"):
            self.fonti_file = []
        nome, sha = os.path.basename(str(path)), _sha_file(path)
        for i, (n, h) in enumerate(self.fonti_file):
            if n == nome and h == sha:
                return i
        self.fonti_file.append((nome, sha))
        return len(self.fonti_file) - 1

    def aggiungi(self, testo, posizione, extra=None):
        n0 = self.n
        if not hasattr(self, "file"):
            self.file = bytearray()
        if len(self.file) < n0:
            self.file.extend(bytes(n0 - len(self.file)))
        if not hasattr(self, "fid"):
            self.fid = array("h")
        if len(self.fid) < n0:
            self.fid.extend(array("h", [0]) * (n0 - len(self.fid)))
        if extra is None:
            extra = tuple(self.catena)
        Flusso.aggiungi(self, testo, posizione, extra)
        self.area.extend(array("i", [self.area_corrente]) * (self.n - n0))
        if not hasattr(self, "fuori"):
            self.fuori = bytearray()
        self.fuori.extend(bytes([self.fuori_corrente]) * (self.n - n0))
        self.file.extend(bytes([self.file_corrente]) * (self.n - n0))
        self.fid.extend(array("h", [self.fid_corrente]) * (self.n - n0))

    def zona(self, nome):
        self.zone.append((self.n, nome))

    def etichetta_qui(self, testo):
        testo = re.sub(r"^\s*(?:\(\(\s*|[«\"“])", "", testo)
        m = RE_ETICHETTA.match(testo)
        if m:
            self.etichette.append((self.n, etichetta_norm(m.group(1))))


def _num_articolo(el):
    for c in el:
        if _ln(c) == "num":
            t = "".join(c.itertext()).lower()
            m = re.search(r"(\d+)\s*[-]?\s*(bis|ter|quater|quinquies|sexies|septies|octies|novies|decies)?", t)
            if m:
                return m.group(1) + (m.group(2) or "")
    return None


def _akn_emetti(g, el, pos, inizio_p=False):
    nome = _ln(el)
    if nome is None or nome in AKN_NOTE:
        return
    prima = g.fuori_corrente
    if getattr(g, "perimetro", None) is not None:
        if nome == "article":
            g.fuori_corrente = 0 if _num_articolo(el) in g.perimetro else 1
            _akn_emetti_dentro(g, el, pos, inizio_p)
            g.fuori_corrente = prima
            return
        art = [a for a in el.iter("{*}article")]
        if art and not any(_num_articolo(a) in g.perimetro for a in art):
            g.fuori_corrente = 1
            _akn_emetti_dentro(g, el, pos, inizio_p)
            g.fuori_corrente = prima
            return
    _akn_emetti_dentro(g, el, pos, inizio_p)


def _akn_emetti_dentro(g, el, pos, inizio_p=False):
    nome = _ln(el)
    eid = el.get("eId")
    cat = getattr(g, "catena", None)
    if eid and cat is not None:
        cat.append(eid)
        try:
            return _akn_emetti_dentro_(g, el, pos, inizio_p, eid, nome)
        finally:
            cat.pop()
    return _akn_emetti_dentro_(g, el, pos, inizio_p, eid, nome)


def _akn_emetti_dentro_(g, el, pos, inizio_p, eid, nome):
    if eid:
        pos = (pos.split(" > ")[0] + " > " + eid) if pos.startswith("all:") else eid
    blocco = nome not in AKN_INLINE
    if blocco:
        g.confine()
    if el.text:
        _akn_testo(g, el.text, pos, nome in ("num", "p") or inizio_p)
    primo = True
    for c in el:
        _akn_emetti(g, c, pos, inizio_p=(nome == "p" and primo and not el.text))
        primo = False
        if c.tail:
            if _ln(c) not in AKN_INLINE:
                g.confine()
            _akn_testo(g, c.tail, pos, False)
    if blocco:
        g.confine()


def _akn_testo(g, t, pos, inizio):
    righe = t.split("\n")
    for k, r in enumerate(righe):
        if k > 0:
            g.confine()
        if (k == 0 and inizio) or k > 0:
            g.etichetta_qui(r)
        g.aggiungi(r + ("\n" if k < len(righe) - 1 else ""), pos)


def _roman(n):
    v = [
        (1000, "m"),
        (900, "cm"),
        (500, "d"),
        (400, "cd"),
        (100, "c"),
        (90, "xc"),
        (50, "l"),
        (40, "xl"),
        (10, "x"),
        (9, "ix"),
        (5, "v"),
        (4, "iv"),
        (1, "i"),
    ]
    s = ""
    for a, r in v:
        while n >= a:
            s += r
            n -= a
    return s


def _forme_nome(nome):
    parti = [re.sub(r"(?i)allegato", "", p) for p in nome.split("-")]
    return [re.sub(r"[\s.]", "", p).lower() for p in parti]


def _chiave_allegato(k):
    k = k.lower()
    m = re.match(r"^(\d+)(.*)$", k)
    f = {k}
    if m:
        f.add(_roman(int(m.group(1))) + m.group(2))
    return f


def _testo_geometrico(tp):
    n = tp.count_chars()
    gl = []
    for i in range(n):
        c = tp.get_text_range(i, 1)
        if not c or c.isspace():
            continue
        l, b, r, t = tp.get_charbox(i)
        if t - b <= 0:
            continue
        gl.append(((b + t) / 2.0, l, r, t - b, c))
    if not gl:
        return ""
    alt = sorted(x[3] for x in gl)[len(gl) // 2]
    tol = 0.5 * alt
    gl.sort(key=lambda x: -x[0])
    righe, cor = [], [gl[0]]
    for x in gl[1:]:
        ym = sum(z[0] for z in cor) / len(cor)
        if abs(x[0] - ym) <= tol:
            cor.append(x)
        else:
            righe.append(cor)
            cor = [x]
    righe.append(cor)
    out = []
    for rg in righe:
        rg.sort(key=lambda z: z[1])
        s, fine = [], None
        for y, l, r, h, c in rg:
            if fine is not None and l - fine > 0.2 * max(h, alt * 0.5):
                s.append(" ")
            s.append(c)
            fine = r
        out.append("".join(s))
    return chr(10).join(out)


def pagine_pdf(path, pagine, ordine="flusso"):
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(path)
    out = []
    for n in pagine:
        tp = doc[n - 1].get_textpage()
        out.append((n, _testo_geometrico(tp) if ordine == "geometrico" else tp.get_text_range()))
    return out


_sha_cache = {}


def _sha_file(p):
    h = _sha_cache.get(p)
    if h is None:
        h = hashlib.sha256(open(p, "rb").read()).hexdigest()
        _sha_cache[p] = h
    return h


def _pagina_con_centri(path, n):
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(path)
    pg = doc[n - 1]
    l0, b0, r0, t0 = pg.get_mediabox()
    tp = pg.get_textpage()
    testo, centri = [], []
    for i in range(tp.count_chars()):
        c = tp.get_text_range(i, 1)
        l, b, r, t = tp.get_charbox(i)
        cc = ((l + r) / 2.0 - l0, t0 - (b + t) / 2.0) if (r > l or t > b) else None
        for u in c:
            testo.append(u)
            centri.append(cc)
    return "".join(testo), centri


def _pagina_geometrica(path, n):
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(path)
    pg = doc[n - 1]
    l0, b0, r0, t0 = pg.get_mediabox()
    tp = pg.get_textpage()
    gl = []
    for i in range(tp.count_chars()):
        c = tp.get_text_range(i, 1)
        if not c or c.isspace():
            continue
        l, b, r, t = tp.get_charbox(i)
        if t - b <= 0:
            continue
        gl.append(((b + t) / 2.0, l, r, t - b, c, ((l + r) / 2.0 - l0, t0 - (b + t) / 2.0)))
    if not gl:
        return "", []
    alt = sorted(x[3] for x in gl)[len(gl) // 2]
    tol = 0.5 * alt
    gl.sort(key=lambda x: -x[0])
    righe, cor = [], [gl[0]]
    for x in gl[1:]:
        ym = sum(z[0] for z in cor) / len(cor)
        if abs(x[0] - ym) <= tol:
            cor.append(x)
        else:
            righe.append(cor)
            cor = [x]
    righe.append(cor)
    testo, centri = [], []
    for k, rg in enumerate(righe):
        if k:
            testo.append(chr(10))
            centri.append(None)
        rg.sort(key=lambda z: z[1])
        fine = None
        for y, l, r, h, c, cc in rg:
            if fine is not None and l - fine > 0.2 * max(h, alt * 0.5):
                testo.append(" ")
                centri.append(None)
            for u in c:
                testo.append(u)
                centri.append(cc)
            fine = r
    return "".join(testo), centri


def _emetti_pdf(g, path, p0, p1, zona, edizione=None, taglio=None, ordine="flusso"):
    prima = g.file_corrente
    prima_fid = g.fid_corrente
    if prima not in (1, 4):
        g.file_corrente = 1
    g.fid_corrente = g.apri_file(path)
    try:
        return _emetti_pdf_(g, path, p0, p1, zona, edizione, taglio, ordine)
    finally:
        g.file_corrente = prima
        g.fid_corrente = prima_fid


def _emetti_pdf_(g, path, p0, p1, zona, edizione=None, taglio=None, ordine="flusso"):
    edizione = edizione or {}
    aree = None
    if getattr(g, "aree_pdf", None):
        aree = g.aree_pdf.get(_sha_file(path))
    geo = set()
    if getattr(g, "pagine_geom", None):
        geo = g.pagine_geom.get(_sha_file(path), set())
    for n, testo in pagine_pdf(path, range(p0, p1 + 1), ordine):
        ap = (aree or {}).get(n)
        centri = None
        if n in geo:
            testo, centri = _pagina_geometrica(path, n)
            g.pagine_geom_lette = getattr(g, "pagine_geom_lette", set()) | {(_sha_file(path), n)}
            if ap:
                g.pagine_con_aree = getattr(g, "pagine_con_aree", set()) | {(_sha_file(path), n)}
        elif ap:
            testo, centri = _pagina_con_centri(path, n)
            g.pagine_con_aree = getattr(g, "pagine_con_aree", set()) | {(_sha_file(path), n)}
        pezzi, pos = [], 0
        for m in re.finditer(r"\r\n|\n|\r", testo):
            pezzi.append((pos, testo[pos : m.start()]))
            pos = m.end()
        pezzi.append((pos, testo[pos:]))
        if taglio:
            righe = taglio(n, [t for _o, t in pezzi])
            s = next(
                i for i in range(len(pezzi) - len(righe) + 1) if [t for _o, t in pezzi[i : i + len(righe)]] == righe
            )
            pezzi = pezzi[s : s + len(righe)]
        inizio_pag = g.n
        for off, r in pezzi:
            g.confine()
            g.etichetta_qui(r)
            n0 = g.n
            g.aggiungi(r + "\n", "%s p.%d" % (zona, n))
            if ap:
                for k in range(n0, g.n):
                    ci = off + g.off[k]
                    cc = centri[ci] if ci < len(centri) else None
                    if cc is None:
                        continue
                    for ia, (x0, y0, x1, y1) in ap:
                        if x0 <= cc[0] <= x1 and y0 <= cc[1] <= y1:
                            g.area[k] = ia
                            break
            g.confine()
        tn = "".join(g.chars[inizio_pag : g.n])
        g.edizione.extend(bytearray(g.n - len(g.edizione)))
        for dich in edizione.get(n, []):
            dn = "".join(_norm_char(c) if c not in _INVISIBILI else "" for c in dich)
            if not dn:
                continue
            i = tn.find(dn)
            while i >= 0 and all(g.edizione[inizio_pag + i + d] for d in range(len(dn))):
                i = tn.find(dn, i + 1)
            if i >= 0:
                for d in range(len(dn)):
                    g.edizione[inizio_pag + i + d] = 1


def _note_in_coda(ps):
    et = []
    for p in ps:
        t = " ".join("".join(p.itertext()).split())
        m = re.match(r"^\(?([a-z]|\d{1,2})\)?\s", t)
        et.append(m.group(1) if m else None)

    def segue(a, b):
        if a.isdigit() and b.isdigit():
            return int(b) == int(a) + 1
        return (not a.isdigit()) and (not b.isdigit()) and ord(b) == ord(a) + 1

    best = len(ps)
    for k in range(len(ps) - 1, -1, -1):
        coda = et[k:]
        if coda[0] is None:
            break
        if (
            coda[0] in ("a", "1")
            and all(x is not None for x in coda)
            and all(segue(coda[i], coda[i + 1]) for i in range(len(coda) - 1))
        ):
            best = k
    return best


def _emetti_formex(g, zip_path, zona):
    prima = g.file_corrente
    prima_fid = g.fid_corrente
    g.file_corrente = 2
    g.fid_corrente = g.apri_file(zip_path)
    try:
        return _emetti_formex_(g, zip_path, zona)
    finally:
        g.file_corrente = prima
        g.fid_corrente = prima_fid


def _emetti_formex_(g, zip_path, zona):
    z = zipfile.ZipFile(zip_path)
    nome = [n for n in z.namelist() if n.endswith(".xml") and ".doc." not in n][0]
    r = etree.fromstring(z.read(nome))
    annessi = list(r.iter("CONS.ANNEX")) or list(r.iter("ANNEX"))
    dich = (getattr(g, "tabelle_formex", None) or {}).get(_sha_file(zip_path)) or {}
    dform = (getattr(g, "formule_formex", None) or {}).get(_sha_file(zip_path)) or {}
    for n_ann, ann in enumerate(annessi, 1):
        posf = {f: k for k, f in enumerate(ann.iter("FORMULA"), 1)}

        def emetti(el):
            if not isinstance(el.tag, str) or el.tag in ("IMG.CNT", "NOTE"):
                return
            if el.tag == "INCL.ELEMENT" and ("IMG:%s" % el.get("FILEREF")) in dich and g.area_corrente < 0:
                ia = dich["IMG:%s" % el.get("FILEREF")]
                ic = el.find("IMG.CNT")
                ps = [c for c in ic if isinstance(c.tag, str)] if ic is not None else []
                kn = _note_in_coda(ps)
                g.formex_trovate = getattr(g, "formex_trovate", set()) | {ia}
                g.img_lette = getattr(g, "img_lette", {})
                g.img_lette.setdefault(ia, []).append(
                    {"p": len(ps), "celle": kn, "note": [" ".join("".join(p.itertext()).split())[:80] for p in ps[kn:]]}
                )
                g.confine()
                g.area_corrente = ia
                try:
                    for p in ps[:kn]:
                        emetti_(p)
                finally:
                    g.area_corrente = -1
                for p in ps[kn:]:
                    emetti_(p)
                return
            if el.tag == "FORMULA" and (n_ann, posf.get(el)) in dform and g.area_corrente < 0:
                ia = dform[(n_ann, posf.get(el))]
                g.formex_trovate = getattr(g, "formex_trovate", set()) | {ia}
                g.area_corrente = ia
                try:
                    emetti_(el)
                finally:
                    g.area_corrente = -1
                return
            pa = el.getparent()
            if (
                el.tag == "CORPUS"
                and pa is not None
                and pa.tag == "TBL"
                and pa.get("NO.SEQ") in dich
                and g.area_corrente < 0
            ):
                ia = dich[pa.get("NO.SEQ")]
                g.formex_trovate = getattr(g, "formex_trovate", set()) | {ia}
                g.area_corrente = ia
                try:
                    emetti_(el)
                finally:
                    g.area_corrente = -1
                return
            emetti_(el)

        def emetti_(el):
            g.confine()
            if el.text:
                if el.tag in ("NO.P", "P", "NP"):
                    g.etichetta_qui(el.text)
                g.aggiungi(el.text, zona)
            for c in el:
                emetti(c)
                if c.tail:
                    g.aggiungi(c.tail, zona)
            g.confine()

        emetti(ann)


def trova_akn(cartelle, codice, sha):
    for d in cartelle:
        if not os.path.isdir(d):
            raise FileNotFoundError("cartella akn_cache inesistente: %s" % d)
        for f in sorted(os.listdir(d)):
            if f.startswith(codice + "_") and f.endswith(".xml"):
                p = os.path.join(d, f)
                if hashlib.sha256(open(p, "rb").read()).hexdigest() == sha:
                    return p
    return None


def grezzo_akn(path, atto_id, fonti, interno, edizione_registro):
    g = Grezzo()
    perim = None
    if ((interno or {}).get("_perimetro") or {}).get("tipo") == "estratto":
        scelti = interno.get("articoli_scelti_dal_word") or interno.get("articoli_scelti")
        if not scelti:
            raise ValueError(
                "perimetro «estratto» senza elenco degli articoli "
                "(_interno.articoli_scelti_dal_word / _interno.articoli_scelti assenti o vuoti)"
            )
        perim = set(re.sub(r"[\s-]", "", str(x)).lower() for x in scelti)
    g.perimetro = perim
    g.fid_corrente = g.apri_file(path)
    r = etree.parse(path).getroot()
    act = r[0]
    da_pdf = fonti["allegati_da_pdf"].get(atto_id)
    sostituiti = {}
    if da_pdf:
        nomi = [a.get("name", "") for a in act.iter("{*}doc")]
        for k, v in da_pdf["allegati"].items():
            fk = _chiave_allegato(k)
            scelta = None
            for nm in nomi:
                f = _forme_nome(nm)
                if f and f[-1] in fk:
                    scelta = nm
                    break
            if scelta is None:
                for nm in nomi:
                    if set(_forme_nome(nm)) & fk:
                        scelta = nm
                        break
            sostituiti[scelta if scelta is not None else ("manca", k)] = (k, v)
    for parte in act:
        nome = _ln(parte)
        if nome in ("preface", "preamble", "body", "conclusions"):
            g.zona(nome)
            g.catena.append("elemento:" + nome)
            _akn_emetti(g, parte, nome)
            g.catena.pop()
        elif nome == "attachments":
            for att in parte:
                docs = [d for d in att.iter("{*}doc")] or [att]
                d = docs[0]
                nm = d.get("name", "allegato")
                g.zona("all:" + nm)
                g.catena.append("nome:" + nm)
                if perim is not None:
                    g.fuori_corrente = 1
                if nm in sostituiti:
                    k, v = sostituiti.pop(nm)
                    _da_pdf(g, fonti, da_pdf, k, v, nm, edizione_registro)
                else:
                    _akn_emetti(g, att, "all:" + nm)
                g.catena.pop()
    for key, (k, v) in list(sostituiti.items()):
        g.zona("all-pdf:" + k)
        _da_pdf(g, fonti, da_pdf, k, v, "all-pdf:" + k, edizione_registro)
    return g


def _da_pdf(g, fonti, da_pdf, k, v, nm, edizione_registro):
    if v.get("tipo") == "formex":
        _emetti_formex(g, fonti["formex_xxxvii"], "all:%s (Formex)" % nm)
        return
    p = da_pdf["pdf"]
    if not os.path.isabs(p):
        p = os.path.join(fonti["source_raw"], p)
    _emetti_pdf(
        g,
        p,
        v["pagine"][0],
        v["pagine"][1],
        "all:%s" % nm,
        edizione_registro,
        ordine=fonti.get("ordine_pdf_allegati", "flusso"),
    )


def grezzo_docx(path):
    g = Grezzo()
    g.file_corrente = 3
    g.fid_corrente = g.apri_file(path)
    z = zipfile.ZipFile(path)
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
    r = etree.fromstring(z.read("word/document.xml"))
    numerazione = _numerazione_docx(z)
    contatori = {}
    npar = [0]

    def emetti(el):
        tag = el.tag
        if not isinstance(tag, str) or tag == MC + "Fallback":
            return
        if tag == W + "p":
            npar[0] += 1
            g.confine()
            lab = _etichetta_auto(el, numerazione, contatori, W)
            testo_p = "".join(t.text or "" for t in el.iter(W + "t"))
            if lab:
                g.etichette.append((g.n, etichetta_norm(lab)))
            else:
                g.etichetta_qui(testo_p)
        elif tag == W + "t":
            g.aggiungi(el.text or "", "par.%d" % npar[0])
        elif tag in (W + "tab", W + "br", W + "cr", W + "tc"):
            g.confine()
        for c in el:
            emetti(c)
        if tag in (W + "p", W + "tc"):
            g.confine()

    g.zona("documento")
    emetti(r)
    return g


def _numerazione_docx(z):
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    if "word/numbering.xml" not in z.namelist():
        return {}
    r = etree.fromstring(z.read("word/numbering.xml"))
    astratti = {}
    for a in r.iter(W + "abstractNum"):
        lv = {}
        for l in a.iter(W + "lvl"):
            il = int(l.get(W + "ilvl"))
            fmt = l.find(W + "numFmt")
            txt = l.find(W + "lvlText")
            st = l.find(W + "start")
            lv[il] = (
                fmt.get(W + "val") if fmt is not None else "decimal",
                txt.get(W + "val") if txt is not None else "",
                int(st.get(W + "val")) if st is not None else 1,
            )
        astratti[a.get(W + "abstractNumId")] = lv
    num = {}
    for n in r.iter(W + "num"):
        a = n.find(W + "abstractNumId")
        if a is not None:
            num[n.get(W + "numId")] = astratti.get(a.get(W + "val"), {})
    return num


def _fmt_num(v, fmt):
    if fmt == "lowerLetter":
        return chr(ord("a") + (v - 1) % 26) * (1 + (v - 1) // 26)
    if fmt == "upperLetter":
        return chr(ord("A") + (v - 1) % 26)
    if fmt == "lowerRoman":
        return _roman(v)
    if fmt == "upperRoman":
        return _roman(v).upper()
    if fmt == "bullet":
        return "-"
    return str(v)


def _etichetta_auto(p, numerazione, contatori, W):
    ppr = p.find(W + "pPr")
    if ppr is None:
        return None
    npr = ppr.find(W + "numPr")
    if npr is None:
        return None
    ni = npr.find(W + "numId")
    il = npr.find(W + "ilvl")
    if ni is None:
        return None
    nid = ni.get(W + "val")
    ilvl = int(il.get(W + "val")) if il is not None else 0
    lv = numerazione.get(nid, {})
    if nid == "0" or ilvl not in lv:
        return None
    c = contatori.setdefault(nid, {})
    fmt, txt, st = lv[ilvl]
    c[ilvl] = c.get(ilvl, st - 1) + 1
    for k in list(c):
        if k > ilvl:
            del c[k]
    if fmt == "bullet" or fmt == "none":
        return "-" if fmt == "bullet" else None

    def rep(m):
        l = int(m.group(1)) - 1
        f = lv.get(l, ("decimal", "", 1))[0]
        return _fmt_num(c.get(l, lv.get(l, ("", "", 1))[2]), f)

    return re.sub(r"%(\d)", rep, txt)


_MESI = [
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
]


def grezzo_pdf_gu(path, codice, data_iso, edizione_registro):
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(path)
    testi = [doc[i].get_textpage().get_text_range() for i in range(len(doc))]
    ult = max(i for i, t in enumerate(testi) if codice in t)
    a, m, gg = data_iso.split("-")
    rx = re.compile(r"DECRETO\s+%d\s*°?\s+%s\s+%s" % (int(gg), _MESI[int(m) - 1], a), re.I)
    prima = None
    for i in range(ult, -1, -1):
        if rx.search(testi[i]):
            prima = i
            break
    g = Grezzo()
    g.file_corrente = 4
    g.fid_corrente = g.apri_file(path)
    g.pagine_atto = (prima + 1, ult + 1)

    def taglio(n, righe):
        if n == prima + 1:
            k = next(i for i, r in enumerate(righe) if rx.search(r))
            righe = righe[k:]
        if n == ult + 1:
            k = max(i for i, r in enumerate(righe) if codice in r)
            righe = righe[:k]
        return righe

    g.zona("gu")
    _emetti_pdf(g, path, prima + 1, ult + 1, "GU", edizione_registro, taglio)
    return g


RX_ETICHETTA_PAR1 = re.compile(r"^\s*art\.?\s+\d[\w./ -]{0,40}\s*$", re.I)
ETICHETTE_TIPO = {
    "articolo": "Art.",
    "titolo": "Titolo",
    "capo": "Capo",
    "sezione": "Sezione",
    "parte": "Parte",
    "libro": "Libro",
    "allegato": "Allegato",
}


class Uscita(Flusso):
    def __init__(self):
        super().__init__()
        self.span = {}
        self.span_nodo = {}


def costruisci_uscita(
    pub,
    interno,
    escludi_celle=None,
    prende=None,
    titolo=True,
    tf_voce=None,
    solo_pieni=False,
    sintetizza=True,
    usa_tf=True,
):
    tf = (interno or {}).get("testo_fonte") or {}
    tf_voce = tf_voce or {}
    escludi_celle = escludi_celle or set()
    u = Uscita()
    u.tf_ignorati = []
    tit = (pub.get("estremi") or {}).get("titolo")
    if tit and titolo:
        u.confine()
        u.aggiungi(tit, "estremi.titolo")

    def campo(n, nome):
        nid = n.get("id")
        for org, d in (("registri della voce", tf_voce), ("_interno", tf)):
            o = d.get(nid) or {}
            if nome in o:
                if solo_pieni and not n.get(nome):
                    u.tf_ignorati.append(
                        {
                            "id": nid,
                            "campo": nome,
                            "origine": org,
                            "caratteri": len(_norm(o[nome])) if isinstance(o[nome], str) else None,
                        }
                    )
                    return n.get(nome)
                return o[nome] if usa_tf else n.get(nome)
        return n.get(nome)

    def si(nid, c):
        return prende is None or prende(nid, c)

    def nodo(n):
        nid = n.get("id", "?")
        u.confine()
        inizio_nodo = u.n
        if si(nid, "etichetta"):
            et = campo(n, "etichetta")
            if sintetizza and et is None and n.get("tipo") in ETICHETTE_TIPO and n.get("num") is not None:
                et = "%s %s" % (ETICHETTE_TIPO[n["tipo"]], n["num"])
            if et:
                u.aggiungi(str(et), nid + "#etichetta", "etichetta")
                u.confine()
        if si(nid, "rubrica"):
            rub = campo(n, "rubrica")
            if rub:
                u.aggiungi(rub, nid + "#rubrica")
                u.confine()
        inizio = u.n
        if si(nid, "testo"):
            t = campo(n, "testo")
            if t:
                u.aggiungi(t, nid + "#testo", "testo")
                u.confine()
        if si(nid, "celle"):
            celle = campo(n, "celle")
            if celle and nid not in escludi_celle:
                for r, riga in enumerate(celle):
                    for c, cella in enumerate(riga):
                        u.confine()
                        u.aggiungi(
                            cella if isinstance(cella, str) else json.dumps(cella, ensure_ascii=False),
                            "%s#celle[%d][%d]" % (nid, r, c),
                        )
                        u.confine()
        if si(nid, "didascalia"):
            did = campo(n, "didascalia") if nid not in escludi_celle else None
            if did:
                u.aggiungi(did, nid + "#didascalia")
                u.confine()
        for f in n.get("figli") or []:
            nodo(f)
        u.span[nid] = (inizio, u.n)
        u.span_nodo[nid] = (inizio_nodo, u.n)

    for p in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
        nodo(p)
    return u


def _testi(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _testi(x)
    elif isinstance(v, list):
        for x in v:
            yield from _testi(x)


class Unita:
    __slots__ = ("riga", "motivo", "origine", "dove", "usata", "voce")

    def __init__(self, riga, motivo, origine, dove):
        self.riga, self.motivo, self.origine, self.dove, self.usata = riga, motivo, origine, dove, False
        self.voce = None


def unita_registro(voci, origine, tipo):
    out = []
    if tipo == "apparato":
        if _OPZ_REG.get("N1", True) and isinstance(voci, dict):
            for k, v in voci.items():
                marca = {"dove": k, "apparato": True}
                for t in _testi(v):
                    for r in str(t).splitlines():
                        rn = _norm(r)
                        if rn:
                            un = Unita(rn, None, origine, k)
                            un.voce = marca
                            out.append(un)
            return out
        for t in _testi(voci or {}):
            for r in str(t).splitlines():
                rn = _norm(r)
                if rn:
                    out.append(Unita(rn, None, origine, None))
        return out
    for x in voci or []:
        t = x["testo"] if isinstance(x, dict) else str(x)
        mot = x.get("motivo") if isinstance(x, dict) else None
        dv = x.get("dove") if isinstance(x, dict) else None
        for r in str(t).splitlines():
            rn = _norm(r)
            if rn:
                un = Unita(rn, mot, origine, dv)
                un.voce = x if isinstance(x, dict) else None
                out.append(un)
    return out


MOTIVI_FILE = {
    "sostituito_da_altra_fonte": {0},
    "apparato_normattiva": {0},
    "segnaposto_abrogazione": {0},
    "intestazione_atto": {0, 4},
    "segnaposto_formato_grafico": {0},
    "materiale_edizione": {1, 2, 3, 4},
}
ZONE_ELEMENTO = ("preface", "preamble", "conclusions", "body")


_RE_TRATTINI = re.compile(r"^\s*-{3,}\s*$")
_RE_AGGIORNAMENTO = re.compile(r"AGGIORNAMENTO\s*\(\s*\d+\s*\)")


def _stacchi_apparato(g):
    st = getattr(g, "_stacchi", None)
    if st is not None:
        return st
    out = []
    for si, seg in enumerate(g.segmenti):
        t = seg[0]
        if _RE_TRATTINI.match(t):
            out.append(bisect.bisect_left(g.seg, si))
        for m in _RE_AGGIORNAMENTO.finditer(t):
            k = bisect.bisect_left(g.seg, si)
            while k < g.n and g.seg[k] == si and g.off[k] < m.start():
                k += 1
            out.append(k)
    g._stacchi = sorted(set(out))
    return g._stacchi


def _voce_file_ok(un, g, pos):
    v = un.voce
    if not isinstance(v, dict) or not v.get("file"):
        return None
    ff = getattr(g, "fonti_file", [])
    fid = getattr(g, "fid", ())
    if pos >= len(fid):
        return False
    nome, sha = ff[fid[pos]] if fid[pos] < len(ff) else (None, None)
    return nome == os.path.basename(str(v["file"])) and sha == v.get("sha256")


def _file_voce(un):
    ff = MOTIVI_FILE.get(un.motivo)
    if "/pagina-" in str(un.dove or ""):
        ff = (ff or {1, 4}) & {1, 4}
    return ff


def _zona_voce(un, nomi_zone):
    d = str(un.dove or "").split("/pagina-")[0]
    ult = d.rsplit("/", 1)[-1] if "/" in d else ""
    if ult in ZONE_ELEMENTO and ult in nomi_zone:
        return ult
    if ult == "intestazione" and nomi_zone == {"gu"}:
        return "pagina_intestazione"
    if nomi_zone == {"documento"}:
        return "documento"
    return None


class Registro:
    def __init__(self, unita, conta, punto=None, A=None, g=None):
        self.conta = conta
        self.g = g
        self._zone_st = None
        self.per_riga = {}
        self.punta = {}
        self.punto = punto
        self.A = A
        self._pt = {}
        for un in unita:
            self.per_riga.setdefault(un.riga, []).append(un)

    def _punto(self, un):
        p = self._pt.get(id(un), 0)
        if p == 0:
            p = self.punto(un) if self.punto else None
            self._pt[id(un)] = p
        return p

    def righe(self):
        out = []
        for r, l in self.per_riga.items():
            if not self.conta or any(not x.usata for x in l):
                out.append(r)
        return sorted(out, key=lambda r: (-len(r), r))

    def disponibili(self, r):
        l = self.per_riga.get(r) or []
        if not self.conta:
            return 10**9 if l else 0
        return sum(1 for x in l if not x.usata)

    def zona_in(self, pos):
        g = self.g
        if self._zone_st is None:
            self._zone_st = [st for st, _n in g.zone]
            self._zone_nomi = set(n for _s, n in g.zone)
        k = bisect.bisect_right(self._zone_st, pos) - 1
        return g.zone[k][1] if k >= 0 else None

    def ammessa(self, un, pos):
        g = self.g
        if g is None or pos is None:
            return True
        if _OPZ_REG.get("VF", True):
            fo = _voce_file_ok(un, g, pos)
            if fo is False:
                return False
            ff = _file_voce(un) if fo is None else None
            if ff is not None:
                fl = getattr(g, "file", b"")
                k = fl[pos] if pos < len(fl) else 0
                if k not in ff:
                    return False
        if _OPZ_REG.get("VP", True) and un.voce is not None:
            _d, pg = _dove_pagina(un.dove)
            if pg is not None and _pagina_grezzo(g, pos) != int(pg):
                return False
        if (
            self.punto is not None
            and self.conta
            and un.voce is not None
            and (_OPZ_REG.get("VA", True) or _OPZ_REG.get("VB", True) or _OPZ_REG.get("VG", True))
        ):
            p = self._punto(un)
            if p == "altrove" and _OPZ_REG.get("VA", True) and g.file_corrente != 3:
                return False
            if isinstance(p, tuple) and _OPZ_REG.get("VB", True) and not (p[0] <= pos <= p[1]):
                return False
            if isinstance(p, tuple) and _OPZ_REG.get("VG", True) and not (p[0] <= pos <= p[1]):
                gp = self.punto.genitore(p) if hasattr(self.punto, "genitore") else None
                if gp is None or not (gp[0] <= pos <= gp[1]):
                    return False
        if _OPZ_REG.get("N3", True) and isinstance(un.voce, dict) and un.voce.get("apparato") and self.conta:
            if not self.apparato_ok(un, pos):
                return False
        if _OPZ_REG.get("VZ", True) and self.punto is not None and self.conta and un.voce is not None:
            if self._punto(un) is None:
                if self._zone_st is None:
                    self.zona_in(0)
                z = _zona_voce(un, self._zone_nomi)
                if z == "pagina_intestazione":
                    pa = getattr(g, "pagine_atto", None)
                    if not pa or _pagina_grezzo(g, pos) != pa[0]:
                        return False
                elif z is None or self.zona_in(pos) != z:
                    return False
        return True

    def occ_ammessa(self, un, r, p):
        k = self.A.find(r, p[0], p[1] + 1)
        while k >= 0:
            if self.g is None or self.ammessa(un, k):
                return True
            k = self.A.find(r, k + 1, p[1] + 1)
        return False

    def apparato_ok(self, un, pos):
        p = self._punto(un) if self.punto else None
        if not isinstance(p, tuple):
            return False
        st = _stacchi_apparato(self.g)
        i = bisect.bisect_right(st, pos) - 1
        return i >= 0 and st[i] >= p[0] and st[i] <= p[1]

    def ammesse(self, r, pos):
        return [un for un in (self.per_riga.get(r) or []) if not un.usata and self.ammessa(un, pos)]

    def prendi(self, r, pos=None):
        l = self.per_riga.get(r)
        if not l:
            return None
        if pos is not None and self.g is not None:
            l = [un for un in l if self.ammessa(un, pos)]
            if not l:
                return None
        if not self.conta:
            return l[0]
        if self.punto is not None and pos is not None:
            senza, orfana, dentro = None, None, None
            for un in l:
                if un.usata:
                    continue
                p = self._punto(un)
                if isinstance(p, tuple):
                    if p[0] <= pos <= p[1]:
                        if dentro is None or (p[1] - p[0]) < (self._punto(dentro)[1] - self._punto(dentro)[0]):
                            dentro = un
                        continue
                    if orfana is None and not self.occ_ammessa(un, r, p):
                        orfana = un
                elif p is None:
                    if senza is None:
                        senza = un
                elif orfana is None:
                    orfana = un
            scelta = dentro or senza or orfana
            if scelta is not None:
                scelta.usata = True
            return scelta
        k = self.punta.get(r, 0)
        while k < len(l) and l[k].usata:
            k += 1
        self.punta[r] = k
        if k >= len(l):
            return None
        l[k].usata = True
        return l[k]


_OPZ_REG = {
    "CW": True,
    "AL": True,
    "VF": True,
    "VZ": True,
    "VP": True,
    "VA": True,
    "VB": True,
    "VG": True,
    "N1": True,
    "N3": True,
}


def _confronta_registro(g, libero, reg, presi_occ=None, mot=None, min_riga=30, quota=0.9, accosto=6):
    preso = bytearray(g.n)
    if reg is None or not any(libero):
        return preso
    righe = reg.righe()
    if not righe:
        return preso
    if presi_occ is None:
        presi_occ = {}
    lunghe = [r for r in righe if len(r) >= min_riga]
    corte = [r for r in righe if len(r) < min_riga]
    A = g.testo()
    tratti = _tratti(libero)
    maxl = min(3000, max(len(r) for r in righe))

    def prendi(r, pos, fine=None):
        fine = pos + len(r) if fine is None else fine
        for s, e, un in presi_occ.get(r, ()):
            if s < fine and pos < e:
                return un
        un = reg.prendi(r, pos)
        if un is not None:
            presi_occ.setdefault(r, []).append((pos, fine, un))
        return un

    stati = []
    occ_esatte = {}
    for a0, b0 in tratti:
        a, b = max(0, a0 - maxl), min(g.n, b0 + maxl)
        run = A[a:b]
        segna = bytearray(b - a)
        smot = {}
        esatte = set()
        si = len(stati)
        for r in lunghe:
            L = len(r)
            k = run.find(r)
            if k >= 0:
                esatte.add(r)
                while k >= 0:
                    if k < b0 - a and k + L > a0 - a:
                        occ_esatte.setdefault(r, {}).setdefault(a + k, []).append((si, k))
                    k = run.find(r, k + 1)
        stati.append((a0, b0, a, b, run, segna, smot, esatte))
    coperti_p1 = bytearray(g.n)
    for r in lunghe:
        oc = occ_esatte.get(r)
        if not oc:
            continue
        L = len(r)
        ordine = sorted(
            oc,
            key=(lambda x: (-(L - sum(coperti_p1[x : x + L])), x))
            if (_OPZ_REG.get("AL", True) and reg.conta)
            else (lambda x: x),
        )
        for x0 in ordine:
            un = prendi(r, x0)
            if un is None:
                continue
            for x in range(x0, x0 + L):
                coperti_p1[x] = 1
            for si, k in oc[x0]:
                segna, smot = stati[si][5], stati[si][6]
                for x in range(k, k + L):
                    segna[x] = 1
                    if un.motivo is not None:
                        smot[x] = un.motivo
    for a0, b0, a, b, run, segna, smot, esatte in stati:

        def tocca(x0, x1):
            return x0 < b0 - a and x1 > a0 - a

        def marca(x0, x1, un):
            for x in range(x0, x1):
                segna[x] = 1
                if un is not None and un.motivo is not None:
                    smot[x] = un.motivo

        for r in lunghe:
            L = len(r)
            if r in esatte:
                continue
            sonde = (r[:12], r[L // 2 - 6 : L // 2 + 6], r[-12:])
            centri = set()
            for so, sd in zip((0, L // 2 - 6, L - 12), sonde):
                k = run.find(sd)
                while k >= 0 and len(centri) < 200:
                    centri.add(max(0, k - so))
                    k = run.find(sd, k + 1)
            for c in sorted(centri):
                w0, w1 = max(0, c - int(0.2 * L) - 10), min(len(run), c + int(1.2 * L) + 10)
                sm = difflib.SequenceMatcher(None, run[w0:w1], r, autojunk=False)
                blocchi = [bl for bl in sm.get_matching_blocks() if bl.size >= 4]
                tot = sum(bl.size for bl in blocchi)
                if tot >= quota * L:
                    x0 = w0 + min(bl.a for bl in blocchi)
                    x1 = w0 + max(bl.a + bl.size for bl in blocchi)
                    if x1 - x0 <= 1.2 * L + 10 and tocca(x0, x1):
                        un = prendi(r, a + x0, a + x1)
                        if un is None:
                            continue
                        for bl in blocchi:
                            marca(w0 + bl.a, w0 + bl.a + bl.size, un)
        ra, rb = a0 - a, b0 - a
        cambiato = True
        while cambiato:
            cambiato = False
            for r in corte:
                L = len(r)
                k = run.find(r)
                while k >= 0:
                    if _OPZ_REG.get("CW", True) and not (
                        g.inizio_parola[a + k] and (a + k + L >= g.n or g.inizio_parola[a + k + L])
                    ):
                        k = run.find(r, k + 1)
                        continue
                    if not all(segna[k : k + L]) and tocca(k, k + L):
                        vicino = any(segna[max(0, k - accosto) : k]) or any(segna[k + L : k + L + accosto])
                        intero = k == ra and k + L == rb
                        bordo = L >= 4 and (k == ra or k + L == rb)
                        if vicino or intero or bordo:
                            un = prendi(r, a + k)
                            if un is not None:
                                marca(k, k + L, un)
                                cambiato = True
                    k = run.find(r, k + 1)
        for x in range(b - a):
            if segna[x]:
                preso[a + x] = 1
                if mot is not None and x in smot:
                    mot[a + x] = smot[x]
    return preso


def _celle_testo(n):
    out = []
    for riga in n.get("celle") or []:
        for c in riga:
            out.append(c if isinstance(c, str) else json.dumps(c, ensure_ascii=False))
    return " ".join(out)


def _tabelle_pubblicate(pub, prefisso, ammessi=None):
    out = []

    def w(n):
        if (
            n.get("tipo") == "tabella"
            and (n.get("id") == prefisso or str(n.get("id", "")).startswith(prefisso + "/"))
            and (ammessi is None or n.get("id") in ammessi)
        ):
            out.append(n)
        for c in n.get("figli") or []:
            w(c)

    for x in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
        w(x)
    return out


def _coppie_tabelle(pub, tabelle_caratteri, ammessi=None):
    from collections import Counter

    out = []
    for chiave, dich in (tabelle_caratteri or {}).items():
        pubb = _tabelle_pubblicate(pub, "%s/%s" % (pub["id"], chiave), ammessi)
        D = [Counter(_norm(" ".join(t.get("righe") or []))) for t in dich]
        P = [Counter(_norm(_celle_testo(n))) for n in pubb]

        def sc(i, j):
            inter = sum((D[i] & P[j]).values())
            return inter / max(1, max(sum(D[i].values()), sum(P[j].values())))

        nd, np_ = len(D), len(P)
        dp = [[0.0] * (np_ + 1) for _ in range(nd + 1)]
        sc_ = [[0.0] * (np_ + 1) for _ in range(nd + 1)]
        scelta = [[None] * (np_ + 1) for _ in range(nd + 1)]
        for i in range(0, nd + 1):
            for j in range(0, np_ + 1):
                if i == 0 and j == 0:
                    continue
                cand = []
                if i > 0:
                    cand.append((dp[i - 1][j], "d"))
                if j > 0:
                    cand.append((dp[i][j - 1], "p"))
                if i > 0 and j > 0:
                    v = sc(i - 1, j - 1)
                    if v > 0:
                        cand.append((dp[i - 1][j - 1] + v, "m"))
                dp[i][j], scelta[i][j] = max(cand, key=lambda x: (x[0], x[1] == "m"))
        i, j, abb = nd, np_, {}
        while i > 0 or j > 0:
            c = scelta[i][j]
            if c == "m":
                abb[i - 1] = j - 1
                i -= 1
                j -= 1
            elif c == "d":
                i -= 1
            else:
                j -= 1
        for k, t in enumerate(dich):
            out.append((chiave, k, t, pubb[abb[k]] if k in abb else None))
    return out


def _tratto_righe(A, righe):
    n = _norm(" ".join(righe))
    if not n:
        return None
    k = A.find(n)
    if k >= 0:
        return (k, k + len(n), "esatto")
    nr = [_norm(r) for r in righe if _norm(r)]
    if not nr:
        return None
    k0 = A.find(nr[0])
    if k0 < 0:
        return None
    k1 = A.find(nr[-1], k0)
    if k1 < 0 or k1 + len(nr[-1]) - k0 > 3 * len(n) + 50:
        return None
    return (k0, k1 + len(nr[-1]), "prima e ultima riga")


def _dove_pagina(dv):
    m = re.match(r"^(.*)/pagina-(\d+)$", str(dv)) if dv else None
    if m:
        return m.group(1), int(m.group(2))
    return dv, None


def _pagina_grezzo(g, k):
    m = re.search(r"p\.(\d+)$", str(g.posizione(k)))
    return int(m.group(1)) if m else None


def _norm(t):
    return "".join(_norm_char(c) for c in str(t) if c not in _INVISIBILI)


def _tratti(mask):
    out, i, n = [], 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def _trova_libero_occ(B, n, occ, inizio_parola_b, s0, s1, vicino=None):
    L, nb = len(n), len(B)
    cand = []
    k = B.find(n, s0, s1)
    while k >= 0:
        fine_ok = (k + L == nb) or inizio_parola_b[k + L]
        if inizio_parola_b[k] and fine_ok and not any(occ[k : k + L]):
            cand.append(k)
        k = B.find(n, k + 1, s1)
    if not cand:
        return None
    if vicino is None:
        return cand[0]
    return min(cand, key=lambda c: abs(c - vicino))


def _indice_uscita(U):
    inizio_U, lU = {}, {}
    for k in range(U.n):
        p = U.segmenti[U.seg[k]][1]
        inizio_U.setdefault(p, k)
        lU[p] = lU.get(p, 0) + 1
    return inizio_U, lU


def _mappa_uscita(u, U, indice=None):
    inizio_U, lU = indice or _indice_uscita(U)
    inizio_u = {}
    m = array("i", [0]) * u.n
    for k in range(u.n):
        p = u.segmenti[u.seg[k]][1]
        s = inizio_u.setdefault(p, k)
        m[k] = inizio_U[p] + (k - s)
    lu = {}
    for k in range(u.n):
        lu[u.segmenti[u.seg[k]][1]] = lu.get(u.segmenti[u.seg[k]][1], 0) + 1
    for p, n in lu.items():
        if lU.get(p) != n:
            raise ValueError("uscita: il campo %s ha lunghezze diverse nella parte e nell'intera" % p)
    return m


def _recupero_in_sequenza(A, B, ma, b2a, perso, inizio_parola_b, min_len=4):
    n = len(A)
    a2b = array("i", [-1]) * n
    for jb in range(len(b2a)):
        if b2a[jb] >= 0 and ma[b2a[jb]]:
            a2b[b2a[jb]] = jb
    rec = bytearray(n)
    nb = len(B)
    i = 0
    while i < n:
        if not perso[i]:
            i += 1
            continue
        j = i
        while j < n and perso[j]:
            j += 1
        pa = i - 1
        while pa >= 0 and a2b[pa] < 0:
            pa -= 1
        pb = j
        while pb < n and a2b[pb] < 0:
            pb += 1
        fine_b0 = a2b[pa] + 1 if pa >= 0 else 0
        fine_b1 = a2b[pb] if pb < n else nb
        frag = A[i:j]
        L = j - i
        if fine_b1 > fine_b0 and (L >= min_len or (fine_b1 - fine_b0) <= 3 * L + 10):
            k = B.find(frag, fine_b0, fine_b1)
            while k >= 0:
                fine_ok = (k + L == nb) or inizio_parola_b[k + L]
                if inizio_parola_b[k] and fine_ok and not any(b2a[x] >= 0 for x in range(k, k + L)):
                    for d in range(L):
                        rec[i + d] = 1
                        b2a[k + d] = i + d
                    break
                k = B.find(frag, k + 1, fine_b1)
        i = j
    return rec


def _aree_per_pdf(interno):
    out = {}
    for ia, a in enumerate((interno or {}).get("aree_pdf") or []):
        for k in ("dove", "file", "sha256", "pagina", "riquadro", "tipo"):
            if k not in a:
                raise KeyError("aree_pdf[%d]: manca la chiave %s" % (ia, k))
        x0, y0, x1, y1 = [float(v) for v in a["riquadro"]]
        out.setdefault(a["sha256"], {}).setdefault(int(a["pagina"]), []).append((ia, (x0, y0, x1, y1)))
    return out


def _pagine_geom(interno):
    out = {}
    for ip, a in enumerate((interno or {}).get("pagine_geometriche") or []):
        for k in ("dove", "file", "sha256", "pagina"):
            if k not in a:
                raise KeyError("pagine_geometriche[%d]: manca la chiave %s" % (ip, k))
        out.setdefault(a["sha256"], set()).add(int(a["pagina"]))
    return out


def _tabelle_formex(interno):
    out = {}
    base = len((interno or {}).get("aree_pdf") or [])
    for it, a in enumerate((interno or {}).get("tabelle_formex") or []):
        for k in ("dove", "file", "sha256", "tbl"):
            if k not in a:
                raise KeyError("tabelle_formex[%d]: manca la chiave %s" % (it, k))
        out.setdefault(a["sha256"], {})[str(a["tbl"])] = base + it
    return out


def _formule_formex(interno):
    out = {}
    base = len((interno or {}).get("aree_pdf") or []) + len((interno or {}).get("tabelle_formex") or [])
    for it, a in enumerate((interno or {}).get("formule_formex") or []):
        for k in ("dove", "file", "sha256", "allegato", "formula"):
            if k not in a:
                raise KeyError("formule_formex[%d]: manca la chiave %s" % (it, k))
        out.setdefault(a["sha256"], {})[(int(a["allegato"]), int(a["formula"]))] = base + it
    return out


def carica_grezzo(pub, interno, fonti):
    Grezzo.aree_pdf = _aree_per_pdf(interno) or None
    Grezzo.tabelle_formex = _tabelle_formex(interno) or None
    Grezzo.formule_formex = _formule_formex(interno) or None
    Grezzo.pagine_geom = _pagine_geom(interno) or None
    try:
        g, p = _carica_grezzo(pub, interno, fonti)
        g.principale = True
        lette = getattr(g, "pagine_geom_lette", set())
        g.anomalie_geom = [
            {
                "tipo": "pagina geometrica che il corpo non legge",
                "dove": a.get("dove"),
                "file": a.get("file"),
                "pagina": a.get("pagina"),
            }
            for a in ((interno or {}).get("pagine_geometriche") or [])
            if (a["sha256"], int(a["pagina"])) not in lette
        ]
        return g, p
    finally:
        Grezzo.aree_pdf = None
        Grezzo.pagine_geom = None
        Grezzo.tabelle_formex = None
        Grezzo.formule_formex = None


def _in_aggiunte(p, pub, fonti):
    if p is not None and os.path.exists(p):
        return p
    f = str(pub["sorgente"].get("file") or "")
    fa = fonti.get("fonti_aggiunte")
    if fa and f.startswith(pub["id"] + "__"):
        q = os.path.join(str(fa), os.path.basename(f))
        if os.path.exists(q):
            return q
    return p


def sha_primaria(sorgente, interno):
    return (((interno or {}).get("espressione_ultima") or {}).get("sha256")) or sorgente["sha256"]


def _carica_grezzo(pub, interno, fonti):
    s = pub["sorgente"]
    sc = s.get("scelta")
    ediz = {}
    pdf_reg = (interno or {}).get("pdf") or {}
    for e in pdf_reg.get("edizione_tolta") or []:
        ediz.setdefault(e["pagina"], []).append(e["testo"])
    if sc == "akn":
        sha = sha_primaria(s, interno)
        p = trova_akn(fonti["akn_cache"], s["codice_redazionale"], sha)
        if not p:
            raise FileNotFoundError("AKN con sha256 %s non trovato" % sha)
        return grezzo_akn(p, pub["id"], fonti, interno, ediz), p
    if sc == "docx":
        p = os.path.join(fonti["source_raw"], s["file"])
        p = _in_aggiunte(p, pub, fonti)
        return grezzo_docx(p), p
    if sc == "pdf_nativo":
        p = None
        for d in fonti["pdf_gu"]:
            if os.path.exists(os.path.join(d, s["file"])):
                p = os.path.join(d, s["file"])
                break
        if p is None:
            p = _in_aggiunte(None, pub, fonti)
        if p is None:
            raise FileNotFoundError("PDF della Gazzetta %s non trovato in %s" % (s["file"], fonti["pdf_gu"]))
        if hashlib.sha256(open(p, "rb").read()).hexdigest() != s["sha256"]:
            raise ValueError("sha256 del PDF diverso")
        return grezzo_pdf_gu(p, s["codice_redazionale"], pub["estremi"]["data"], ediz), p
    if sc == "pdf_ocr":
        p = None
        for d in list(fonti.get("pdf_gu") or []) + list(fonti.get("pdf_ocr") or []):
            if os.path.exists(os.path.join(d, s["file"])):
                p = os.path.join(d, s["file"])
                break
        if p is None:
            p = _in_aggiunte(None, pub, fonti)
        if p is None and os.path.isabs(s["file"]) and os.path.exists(s["file"]):
            p = s["file"]
        if p is None:
            raise FileNotFoundError("PDF %s non trovato in pdf_gu/pdf_ocr" % s["file"])
        if hashlib.sha256(open(p, "rb").read()).hexdigest() != s["sha256"]:
            raise ValueError("sha256 del PDF diverso")
        return grezzo_pdf_ocr(p, s["codice_redazionale"], pub["estremi"]["data"], ediz, fonti), p
    raise ValueError("scelta sconosciuta: %r" % sc)


MOTIVI_ALTRA_FONTE_FORME = ("eId", "elemento", "nome")
_cache_xml = {}


def _file_altra_fonte(fonti, nome, sha):
    for d in fonti["akn_cache"]:
        if not os.path.isdir(d):
            raise FileNotFoundError("cartella akn_cache inesistente: %s" % d)
        p = os.path.join(d, nome)
        if os.path.exists(p):
            h = hashlib.sha256(open(p, "rb").read()).hexdigest()
            if h != sha:
                raise ValueError("altre_fonti: sha256 di %s diverso (dichiarato %s, file %s)" % (nome, sha, h))
            return p
    raise FileNotFoundError("altre_fonti: file %s non trovato in %s" % (nome, fonti["akn_cache"]))


def _radice(p):
    r = _cache_xml.get(p)
    if r is None:
        if len(_cache_xml) > 64:
            _cache_xml.clear()
        r = etree.parse(p).getroot()
        _cache_xml[p] = r
    return r


def _elemento_altra_fonte(root, nel_file):
    if not isinstance(nel_file, dict) or len(nel_file) != 1:
        raise ValueError("altre_fonti: nel_file non valido: %r" % (nel_file,))
    ((forma, val),) = nel_file.items()
    if forma == "eId":
        els = [e for e in root.iter() if isinstance(e.tag, str) and e.get("eId") == val]
    elif forma == "elemento":
        els = [e for e in root.iter() if _ln(e) == val]
    elif forma == "nome":
        els = []
        for e in root.iter("{*}attachment"):
            docs = [d for d in e.iter("{*}doc")]
            if docs and docs[0].get("name") == val:
                els.append(e)
    else:
        raise ValueError("altre_fonti: forma di nel_file sconosciuta: %r" % forma)
    if len(els) != 1:
        raise ValueError("altre_fonti: %r individua %d elementi (deve essere 1)" % (nel_file, len(els)))
    return els[0], forma


_SUFF = (
    r"(?:\s*-?\s*(?:bis|ter|quater|quinquies|sexies|septies|octies|novies|nonies|decies|undecies|"
    r"duodecies|terdecies|quaterdecies|quinquiesdecies|sexiesdecies|septiesdecies))?"
)
RX_TIPO_NODO = {
    "co": re.compile(r"^\d+" + _SUFF + r"\s*\.(?!\d)", re.I),
    "lett": re.compile(r"^[a-z]{1,2}" + _SUFF + r"\s*\)", re.I),
    "num": re.compile(r"^\d+" + _SUFF + r"\s*\)", re.I),
}


def _testo_da(g, k, quanto=48):
    s = g.seg[k]
    out = g.segmenti[s][0][g.off[k] :]
    while len(out) < quanto and s + 1 < len(g.segmenti):
        s += 1
        out += g.segmenti[s][0]
    return out


def _spazi_punti(g):
    sp = {}
    k = 0
    n = g.n
    while k < n:
        s = g.seg[k]
        j = k
        while j + 1 < n and g.seg[j + 1] == s:
            j += 1
        ex = g.segmenti[s][2]
        for c in ex if isinstance(ex, tuple) else ():
            a = sp.get(c)
            if a is None:
                sp[c] = [k, j]
            else:
                if k < a[0]:
                    a[0] = k
                if j > a[1]:
                    a[1] = j
        k = j + 1
    return sp


def _taglia(g, s, e, zona):
    h = Grezzo()
    h.perimetro = None
    h.chars = list(g.testo()[s:e])
    h.n = e - s
    h.seg = array("i", g.seg[s:e])
    h.off = array("i", g.off[s:e])
    h.inizio_parola = bytearray(g.inizio_parola[s:e])
    if h.n:
        h.inizio_parola[0] = 1
    h.segmenti = g.segmenti
    h.etichette = [(p - s, l) for p, l in g.etichette if s <= p < e]
    h.zone = [(0, zona)]
    h.righe_inizio = [p - s for p in g.righe_inizio if s <= p < e]
    h.edizione = bytearray(h.n)
    h.fuori = bytearray(h.n)
    h.file = bytearray(g.file[s:e]) if len(getattr(g, "file", b"")) >= e else bytearray(h.n)
    h.fonti_file = list(getattr(g, "fonti_file", []))
    h.fid = array("h", g.fid[s:e]) if len(getattr(g, "fid", ())) >= e else array("h", [0]) * h.n
    return h


def tratto_da(g, da, dove, anomalie=None, voce=None, profilo=None):
    A = g.testo()
    D = _norm(da)
    inizi = sorted(set(p for p in g.righe_inizio if p < g.n))
    s = next((p for p in inizi if D and A.startswith(D, p)), None)
    nota = None
    if s is None:
        k = A.find(D) if D else -1
        if k < 0:
            if anomalie is not None:
                anomalie.append(
                    {
                        "tipo": "da: riga non trovata nell'elemento (si confronta tutto l'elemento)",
                        "voce": voce,
                        "da": da,
                    }
                )
            return 0, g.n, "da non trovato"
        s = k
        nota = "da non a inizio riga"
        if anomalie is not None:
            anomalie.append({"tipo": "da: testo trovato ma non a inizio riga", "voce": voce, "da": da})
    ultimo = str(dove).rsplit("/", 1)[-1]
    if ultimo.startswith("par-") and profilo == "attachment_articolo":
        dopo = [t for t in inizi if t > s]
        return s, (dopo[0] if dopo else g.n), (nota or "paragrafo: una riga")
    m = re.match(r"^(co|lett|num)-", ultimo)
    if not m:
        if anomalie is not None:
            anomalie.append(
                {
                    "tipo": "da: tipo del nodo non riconosciuto (fino alla fine dell'elemento)",
                    "voce": voce,
                    "dove": dove,
                }
            )
        return s, g.n, nota
    rx = RX_TIPO_NODO[m.group(1)]
    if not any(rx.match(re.sub(r"^[\s(«\"“']*", "", _testo_da(g, t))) for t in inizi):
        dopo = [t for t in inizi if t > s]
        return s, (dopo[0] if dopo else g.n), (nota or "senza etichette: una riga")
    for t in inizi:
        if t <= s:
            continue
        testo = re.sub(r"^[\s(«\"“']*", "", _testo_da(g, t))
        if rx.match(testo):
            return s, t, nota
    return s, g.n, nota


def grezzo_altra_fonte(path, nel_file, parte, da=None, dove=None, anomalie=None, voce=None, profilo=None):
    el, forma = _elemento_altra_fonte(_radice(path), nel_file)
    g = Grezzo()
    g.fid_corrente = g.apri_file(path)
    g.perimetro = None
    base = os.path.basename(path)
    pos = el.get("eId") or (("all:" + str(nel_file.get("nome"))) if forma == "nome" else _ln(el))
    g.zona("%s:%s" % (base, pos))
    if forma == "nome":
        g.catena.append("nome:" + str(nel_file.get("nome")))
    elif forma == "elemento":
        g.catena.append("elemento:" + str(nel_file.get("elemento")))
    if parte == "tutto":
        _akn_emetti_dentro(g, el, pos)
    elif parte == "rubrica":
        for h in el:
            if _ln(h) == "heading":
                _akn_emetti_dentro(g, h, pos)
    elif parte == "intestazione":
        for h in el:
            if _ln(h) in ("num", "heading"):
                _akn_emetti_dentro(g, h, pos)
    else:
        raise ValueError("altre_fonti: parte sconosciuta: %r" % parte)
    g.edizione = bytearray(g.n)
    g.fuori = bytearray(g.n)
    if da is not None:
        s, e, _nota = tratto_da(g, da, dove, anomalie, voce, profilo)
        return _taglia(g, s, e, "%s:%s (da)" % (base, pos))
    return g


def _id_dentro(x, y):
    return x == y or x.startswith(y + "/")


def _prepara_altre_fonti(pub, voci, fonti, anomalie):
    atto = pub["id"]
    ids = {}

    def w(n, padre):
        ids[n.get("id")] = padre
        for f in n.get("figli") or []:
            w(f, n.get("id"))

    for x in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
        w(x, None)
    da_pdf = (fonti["allegati_da_pdf"].get(atto) or {}).get("allegati") or {}
    pdf_ids = ["%s/all-%s" % (atto, str(k).lower()) for k in da_pdf]
    motivi_af = fonti.get("motivi_altra_fonte")
    gruppi, chiavi = [], {}
    for iv, v in enumerate(voci):
        for k in ("dove", "file", "sha256", "nel_file", "parte", "motivo"):
            if k not in v:
                raise KeyError("altre_fonti[%d]: manca la chiave %s" % (iv, k))
        if motivi_af is not None and v["motivo"] not in motivi_af:
            anomalie.append({"tipo": "motivo di altre_fonti fuori elenco", "voce": iv, "motivo": v["motivo"]})
        if v["parte"] not in ("tutto", "rubrica", "intestazione"):
            raise ValueError("altre_fonti[%d]: parte %r" % (iv, v["parte"]))
        dove = []
        for d in v["dove"]:
            if d not in ids:
                anomalie.append({"tipo": "dove inesistente nell'uscita", "voce": iv, "dove": d})
                continue
            if v["parte"] == "tutto" and any(_id_dentro(d, p) for p in pdf_ids):
                anomalie.append(
                    {
                        "tipo": "dove dentro un allegato preso dal PDF (precedenza al PDF, regola 3)",
                        "voce": iv,
                        "dove": d,
                        "file": v["file"],
                    }
                )
                continue
            dove.append(d)
        for x in v["dove"]:
            for y in v["dove"]:
                if x != y and _id_dentro(x, y):
                    anomalie.append({"tipo": "dove annidati nella stessa voce", "voce": iv, "dove": [y, x]})
        if not dove:
            anomalie.append(
                {"tipo": "voce che non copre nessun nodo", "voce": iv, "file": v["file"], "nel_file": v["nel_file"]}
            )
            continue
        if "da" in v and len(v["dove"]) != 1:
            anomalie.append({"tipo": "da con piu' di un id in dove", "voce": iv, "dove": v["dove"]})
        chiave = (v["file"], v["sha256"], json.dumps(v["nel_file"], sort_keys=True), v["parte"], v.get("da"))
        if chiave in chiavi:
            gr = gruppi[chiavi[chiave]]
            anomalie.append(
                {
                    "tipo": "piu' voci con lo stesso corpo grezzo (confrontate insieme)",
                    "voci": [gr["voci"][0], iv],
                    "file": v["file"],
                    "nel_file": v["nel_file"],
                }
            )
        else:
            chiavi[chiave] = len(gruppi)
            gr = {
                "file": v["file"],
                "sha256": v["sha256"],
                "nel_file": v["nel_file"],
                "parte": v["parte"],
                "da": v.get("da"),
                "motivi": [],
                "voci": [],
                "dove": [],
                "registri": {"testo_fonte": {}, "apparato": [], "scartato": [], "spostato": []},
            }
            gruppi.append(gr)
        gr["voci"].append(iv)
        gr["motivi"].append(v["motivo"])
        gr["dove"].extend(dove)
        r = v.get("registri") or {}
        for idn, campi in (r.get("testo_fonte") or {}).items():
            gr["registri"]["testo_fonte"].setdefault(idn, {}).update(campi)
        if r.get("apparato"):
            gr["registri"]["apparato"].append(r["apparato"])
        gr["registri"]["scartato"].extend(r.get("scartato") or [])
        gr["registri"]["spostato"].extend(r.get("spostato") or [])
    tutto, rubrica = {}, {}
    for gi, gr in enumerate(gruppi):
        dest = tutto if gr["parte"] == "tutto" else rubrica
        for d in gr["dove"]:
            if d in dest and dest[d] != gi:
                raise ValueError("altre_fonti: il nodo %s sta nel dove di due voci con la stessa parte" % d)
            dest[d] = gi
    return gruppi, tutto, rubrica, ids


def _fai_punto(g, atto, provenienza, dove_voce, ancestri=True):
    sp = _spazi_punti(g)

    def punto(un):
        d, _pg = _dove_pagina(un.dove)
        d = str(d or "")
        if not d.startswith(atto + "/"):
            return None
        m_att = re.match(r"^.*/attachment «(.+)»$", d)
        if m_att:
            c = "nome:" + m_att.group(1)
            return tuple(sp[c]) if c in sp else "altrove"
        chiave = None
        prima = None
        x = d
        while x.startswith(atto + "/"):
            pv = provenienza.get(x)
            if isinstance(pv, dict) and pv:
                ((forma, val),) = list(pv.items())[:1]
                c = val if forma == "eId" else "%s:%s" % (forma, val)
                if prima is None:
                    prima = c
                if c in sp or not ancestri:
                    chiave = c
                    break
            x = x.rsplit("/", 1)[0]
        chiave = chiave if chiave is not None else prima
        if chiave is not None and chiave in sp:
            return tuple(sp[chiave])
        if dove_voce and any(_id_dentro(d, dv) for dv in dove_voce):
            return (0, max(0, g.n - 1))
        if chiave is None:
            return None
        return "altrove"

    genitore = {}
    for seg in g.segmenti:
        ex = seg[2] if len(seg) > 2 else None
        if isinstance(ex, tuple):
            for i in range(1, len(ex)):
                genitore.setdefault(ex[i], ex[i - 1])
    per_span = {}
    for k, v in sp.items():
        per_span.setdefault(tuple(v), []).append(k)
    cache = {}

    def genitore_di(p):
        if p in cache:
            return cache[p]
        out = None
        for k in per_span.get(tuple(p), []):
            x = genitore.get(k)
            while x is not None and x in sp and tuple(sp[x]) == tuple(p):
                x = genitore.get(x)
            if x is not None and x in sp and not str(x).startswith("elemento:"):
                q = tuple(sp[x])
                if out is None or (q[1] - q[0]) < (out[1] - out[0]):
                    out = q
        cache[p] = out
        return out

    punto.genitore = genitore_di
    return punto


def _possessori(pub, tutto, rubrica):
    pos = {}

    def w(n, cur):
        nid = n.get("id")
        if nid in tutto:
            cur = tutto[nid]
        pos[nid] = cur
        for f in n.get("figli") or []:
            w(f, cur)

    for x in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
        w(x, None)

    def di(nid, campo):
        if campo == "rubrica" and nid in rubrica:
            return rubrica[nid]
        return pos.get(nid)

    return di, pos


class Esito(dict):
    @property
    def bloccante(self):
        return self["persi"] > 0


def _nodi_sotto(pub, ids):
    out = []

    def w(n, dentro):
        dentro = dentro or n.get("id") in ids
        if dentro:
            out.append(n)
        for f in n.get("figli") or []:
            w(f, dentro)

    for x in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
        w(x, False)
    return out


MOTIVI_AREA = ("intestazione_ripetuta", "materiale_edizione", "bordo_tabella", "escluso_per_decisione")


def _aree_confronto(g, A, ed, pub, interno, reg_sca, reg_app, occupato, escludi, ammessi, motivi_area=MOTIVI_AREA):
    from collections import Counter

    vuoto = bytearray(g.n)
    esiti = []
    aree = list((interno or {}).get("aree_pdf") or []) + [
        dict(t, tipo="tabella", formex=True) for t in ((interno or {}).get("tabelle_formex") or [])
    ]
    area_ok, area_sca, area_app, area_persi, area_mot = (
        bytearray(g.n),
        bytearray(g.n),
        bytearray(g.n),
        bytearray(g.n),
        {},
    )
    if not aree or not getattr(g, "principale", False):
        return esiti, area_ok, area_sca, area_app, area_persi, area_mot
    gruppi = {}
    for ia, a in enumerate(aree):
        gruppi.setdefault(tuple(a["dove"]), []).append(ia)
    for i in range(len(aree)):
        for j in range(i + 1, len(aree)):
            a, b = aree[i], aree[j]
            if a.get("formex") or b.get("formex"):
                if (
                    a.get("formex")
                    and b.get("formex")
                    and a["sha256"] == b["sha256"]
                    and str(a["tbl"]) == str(b["tbl"])
                ):
                    esiti.append({"anomalia": "tabelle formex ripetute", "aree": [i, j], "tbl": a["tbl"]})
                continue
            if a["sha256"] == b["sha256"] and int(a["pagina"]) == int(b["pagina"]):
                ax0, ay0, ax1, ay1 = a["riquadro"]
                bx0, by0, bx1, by1 = b["riquadro"]
                if min(ax1, bx1) > max(ax0, bx0) and min(ay1, by1) > max(ay0, by0):
                    esiti.append({"anomalia": "aree sovrapposte", "aree": [i, j], "pagina": a["pagina"]})
    per_area = Counter(g.area[k] for k in range(g.n) if g.area[k] >= 0 and not ed[k])
    pagine_lette = getattr(g, "pagine_con_aree", set())
    for ia, a in enumerate(aree):
        if per_area.get(ia, 0) == 0:
            if a.get("formex"):
                letta = ia in getattr(g, "formex_trovate", set())
                esiti.append(
                    {
                        "anomalia": "tabella formex senza caratteri"
                        if letta
                        else "tabella formex che il corpo non legge",
                        "area": ia,
                        "dove": a["dove"],
                        "tbl": a["tbl"],
                    }
                )
                continue
            letta = (a["sha256"], int(a["pagina"])) in pagine_lette
            esiti.append(
                {
                    "anomalia": "area senza caratteri" if letta else "area su una pagina che il corpo non legge",
                    "area": ia,
                    "dove": a["dove"],
                    "pagina": a["pagina"],
                }
            )
    ids_pub = set()

    def w(n):
        ids_pub.add(n.get("id"))
        for f in n.get("figli") or []:
            w(f)

    for x in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
        w(x)
    for dove, membri in gruppi.items():
        rec = {"dove": list(dove), "aree": membri, "tipo": aree[membri[0]]["tipo"]}
        mancanti = [d for d in dove if d not in ids_pub]
        estranei = [d for d in dove if d in ids_pub and ammessi is not None and d not in ammessi]
        if mancanti or estranei:
            rec["anomalia"] = "dove inesistente" if mancanti else "dove di un'altra fonte"
            rec["id"] = mancanti or estranei
            esiti.append(rec)
            continue
        pos = [k for k in range(g.n) if g.area[k] in membri and not ed[k]]
        if not pos:
            rec["anomalia"] = "gruppo senza caratteri"
            esiti.append(rec)
            continue
        tipo = rec["tipo"]
        testi = []
        for n in _nodi_sotto(pub, set(dove)):
            if tipo == "tabella" and n.get("celle"):
                testi.append(_celle_testo(n))
                escludi.add(n.get("id"))
            elif tipo != "tabella" and n.get("didascalia"):
                testi.append(str(n.get("didascalia")))
                escludi.add(n.get("id"))
        cu = Counter(_norm(" ".join(testi)))
        tg = "".join(A[k] for k in pos)
        cgz = Counter(tg)
        gres = Counter(cgz)
        coperti = []
        usati_tg = bytearray(len(tg))
        tu_txt = _norm(" ".join(testi))

        def del_dove(un):
            d0, _pg = _dove_pagina(un.dove)
            if _OPZ_REG.get("N3", True) and isinstance(un.voce, dict) and un.voce.get("apparato"):
                return False
            if motivi_area is not None and un.motivo is not None and un.motivo not in motivi_area:
                return False
            if _OPZ_REG.get("VF", True) and pos:
                fo = _voce_file_ok(un, g, pos[0])
                if fo is False:
                    return False
                ff = _file_voce(un) if fo is None else None
                fl = getattr(g, "file", b"")
                if ff is not None and (fl[pos[0]] if pos[0] < len(fl) else 0) not in ff:
                    return False
            return bool(d0) and any(_id_dentro(str(d0), x) or _id_dentro(x, str(d0)) for x in dove)

        for nome_reg, reg in (("scartato", reg_sca), ("apparato", reg_app)):
            for r in reg.righe():
                if not any(del_dove(x) and not x.usata for x in reg.per_riga.get(r, [])):
                    continue
                cr = Counter(r)
                in_piu = tg.count(r) - tu_txt.count(r)
                k = tg.find(r)
                while k >= 0 and in_piu > 0 and (cr - gres) == Counter():
                    if any(usati_tg[k : k + len(r)]):
                        k = tg.find(r, k + 1)
                        continue
                    un = next((x for x in reg.per_riga.get(r, []) if del_dove(x) and not x.usata), None)
                    if un is None:
                        break
                    if reg.conta:
                        un.usata = True
                    gres = gres - cr
                    for x in range(k, k + len(r)):
                        usati_tg[x] = 1
                    coperti.append((k, len(r), nome_reg, un.motivo))
                    in_piu -= 1
                    k = tg.find(r, k + len(r))
        diff = gres - cu
        for nome_reg, reg in (("scartato", reg_sca), ("apparato", reg_app)):
            for r in reg.righe():
                if not diff:
                    break
                if tg.find(r) >= 0:
                    continue
                cr = Counter(r)
                while (cr - diff) == Counter():
                    un = next((x for x in reg.per_riga.get(r, []) if del_dove(x) and not x.usata), None)
                    if un is None:
                        break
                    if reg.conta:
                        un.usata = True
                    diff = diff - cr
                    for c in r:
                        x = next((x for x in range(len(tg) - 1, -1, -1) if tg[x] == c and not usati_tg[x]), None)
                        if x is None:
                            continue
                        usati_tg[x] = 1
                        coperti.append((x, 1, nome_reg, un.motivo))
        for k, L, nome_reg, motivo in coperti:
            for x in range(k, k + L):
                gx = pos[x]
                occupato[gx] = 1
                if nome_reg == "scartato":
                    area_sca[gx] = 1
                    area_mot[gx] = motivo
                else:
                    area_app[gx] = 1
        resto = dict(diff)
        persi = 0
        for x in range(len(tg) - 1, -1, -1):
            gx = pos[x]
            occupato[gx] = 1
            if usati_tg[x]:
                continue
            c = tg[x]
            if resto.get(c, 0) > 0:
                resto[c] -= 1
                area_persi[gx] = 1
                persi += 1
            else:
                area_ok[gx] = 1
        rec.update(
            {
                "caratteri_grezzo": len(tg),
                "caratteri_uscita": sum(cu.values()),
                "uscita": len(tg) - persi - sum(L for _k, L, _n, _m in coperti),
                "scartato": sum(L for _k, L, n_, _m in coperti if n_ == "scartato"),
                "apparato": sum(L for _k, L, n_, _m in coperti if n_ == "apparato"),
                "persi": persi,
                "differenza_grezzo_meno_uscita": dict(diff),
                "differenza_uscita_meno_grezzo": dict(cu - gres),
            }
        )
        esiti.append(rec)
    return esiti, area_ok, area_sca, area_app, area_persi, area_mot


def _formule_confronto(
    g, A, ed, u, B, b2a, mb, interno, formule, reg_sca, reg_app, area_ok, area_sca, area_persi, area_mot
):
    from collections import Counter

    esiti = []
    base = len((interno or {}).get("aree_pdf") or []) + len((interno or {}).get("tabelle_formex") or [])
    trovate = getattr(g, "formex_trovate", set())
    gruppi = {}
    for it, a in enumerate(formule):
        gruppi.setdefault(tuple(a["dove"]), []).append(base + it)
    for dove, membri in gruppi.items():
        rec = {"dove": list(dove), "aree": membri, "tipo": "formula"}
        pos = [k for k in range(g.n) if g.area[k] in membri and not ed[k]]
        mancanti = [m for m in membri if m not in trovate]
        if mancanti:
            esiti.append({"anomalia": "formula formex che il corpo non legge", "aree": mancanti, "dove": list(dove)})
        if not pos:
            if not mancanti:
                esiti.append({"anomalia": "formula formex senza caratteri", "aree": membri, "dove": list(dove)})
            continue
        liberi = [
            j
            for j in range(u.n)
            if b2a[j] < 0 and str(u.posizione(j)).split("#")[0] in dove and str(u.posizione(j)).endswith("#testo")
        ]
        if not any(str(u.posizione(j)).split("#")[0] in dove for j in range(u.n)):
            esiti.append({"anomalia": "dove della formula senza testo nell'uscita", "dove": list(dove)})
        tg = "".join(A[k] for k in pos)
        cu = Counter(B[j] for j in liberi)
        tu_txt = "".join(B[j] for j in liberi)
        gres = Counter(tg)
        usati = bytearray(len(tg))
        coperti = []

        def del_dove(un):
            d0, _pg = _dove_pagina(un.dove)
            if _OPZ_REG.get("N3", True) and isinstance(un.voce, dict) and un.voce.get("apparato"):
                return False
            if un.motivo is not None and un.motivo not in MOTIVI_AREA:
                return False
            if _OPZ_REG.get("VF", True) and pos:
                fo = _voce_file_ok(un, g, pos[0])
                if fo is False:
                    return False
                ff = _file_voce(un) if fo is None else None
                fl = getattr(g, "file", b"")
                if ff is not None and (fl[pos[0]] if pos[0] < len(fl) else 0) not in ff:
                    return False
            return bool(d0) and any(_id_dentro(str(d0), x) or _id_dentro(x, str(d0)) for x in dove)

        for reg in (reg_sca, reg_app):
            for r in reg.righe():
                if not any(del_dove(x) and not x.usata for x in reg.per_riga.get(r, [])):
                    continue
                cr = Counter(r)
                in_piu = tg.count(r) - tu_txt.count(r)
                k = tg.find(r)
                while k >= 0 and in_piu > 0 and (cr - gres) == Counter():
                    if any(usati[k : k + len(r)]):
                        k = tg.find(r, k + 1)
                        continue
                    un = next((x for x in reg.per_riga.get(r, []) if del_dove(x) and not x.usata), None)
                    if un is None:
                        break
                    if reg.conta:
                        un.usata = True
                    gres = gres - cr
                    for x in range(k, k + len(r)):
                        usati[x] = 1
                    coperti.append((k, len(r), un.motivo))
                    in_piu -= 1
                    k = tg.find(r, k + len(r))
        diff = gres - cu
        resto = dict(diff)
        persi = 0
        for k, L, motivo in coperti:
            for x in range(k, k + L):
                area_sca[pos[x]] = 1
                area_mot[pos[x]] = motivo
        per_lettera = {}
        for j in liberi:
            per_lettera.setdefault(B[j], []).append(j)
        for x in range(len(tg) - 1, -1, -1):
            if usati[x]:
                continue
            c = tg[x]
            if resto.get(c, 0) > 0:
                resto[c] -= 1
                area_persi[pos[x]] = 1
                persi += 1
            else:
                area_ok[pos[x]] = 1
                lj = per_lettera.get(c)
                if lj:
                    j = lj.pop()
                    b2a[j] = pos[x]
                    mb[j] = 1
        rec.update(
            {
                "caratteri_grezzo": len(tg),
                "caratteri_uscita_liberi": len(liberi),
                "uscita": len(tg) - persi - sum(L for _k, L, _m in coperti),
                "scartato": sum(L for _k, L, _m in coperti),
                "persi": persi,
                "differenza_grezzo_meno_uscita": dict(diff),
                "differenza_uscita_meno_grezzo": dict(cu - gres),
            }
        )
        esiti.append(rec)
    return esiti


def _tassella_pezzi(s, voci):
    if not s or not voci:
        return None
    dietro = [None] * (len(s) + 1)
    dietro[0] = (-1, None)
    for i in range(len(s)):
        if dietro[i] is not None:
            for v in voci:
                if s.startswith(v, i) and dietro[i + len(v)] is None:
                    dietro[i + len(v)] = (i, v)
    if dietro[len(s)] is None:
        return None
    out, j = [], len(s)
    while j > 0:
        i, v = dietro[j]
        out.append((i, v))
        j = i
    return out[::-1]


def _nodo_dell_etichetta(seg, profilo=None):
    if seg[2] == "etichetta":
        return str(seg[1]).split("#")[0]
    if (
        profilo == "attachment_articolo"
        and str(seg[1]).endswith("/par-1#testo")
        and RX_ETICHETTA_PAR1.match(seg[0] or "")
    ):
        return str(seg[1])[: -len("/par-1#testo")]
    return None


def _confronta_fonte(
    g, path, pub, interno, fai_uscita, tab_dich, tab_ammessi, reg_app, reg_sca, spostati, opz, nome_fonte
):
    from collections import Counter, defaultdict

    atto = pub["id"]
    fu = getattr(g, "fuori", bytearray()) + bytearray(max(0, g.n - len(getattr(g, "fuori", b""))))
    tg, A = g.parole()
    ed0 = g.edizione + bytearray(g.n - len(g.edizione))
    ed = bytearray(1 if (ed0[i] or fu[i]) else 0 for i in range(g.n))
    tab_esiti, tab_tratti, escludi = [], [], set()
    occupato = bytearray(g.n)
    formule = list((interno or {}).get("formule_formex") or []) if opz.get("FF", True) else []
    aree_esiti, area_ok, area_sca, area_app, area_persi, area_mot = _aree_confronto(
        g,
        A,
        ed,
        pub,
        interno if opz.get("R3B", True) else {},
        reg_sca,
        reg_app,
        occupato,
        escludi,
        tab_ammessi,
        MOTIVI_AREA if opz.get("B2", True) else None,
    )
    if formule and getattr(g, "principale", False) and len(g.area) == g.n:
        nform = len((interno or {}).get("aree_pdf") or []) + len((interno or {}).get("tabelle_formex") or [])
        for k in range(g.n):
            if g.area[k] >= nform and not ed[k]:
                occupato[k] = 1
    for chiave, k, t, nodo in _coppie_tabelle(pub, tab_dich, tab_ammessi):
        tr = _tratto_righe(A, t.get("righe") or [])
        rec = {
            "allegato": chiave,
            "indice": k,
            "forma": t.get("forma"),
            "fonte": nome_fonte,
            "pubblicata": nodo.get("id") if nodo else None,
        }
        if tr is not None and any(occupato[tr[0] : tr[1]]):
            tr = None
        if tr is None:
            rec["esito"] = "righe non trovate nel corpo grezzo"
            tab_esiti.append(rec)
            continue
        if nodo is None:
            rec["esito"] = "nessuna tabella pubblicata abbinata"
            rec["tratto"] = [tr[0], tr[1]]
            tab_esiti.append(rec)
            continue
        s0, s1, modo = tr
        for x in range(s0, s1):
            occupato[x] = 1
        cg_ = Counter(A[s0:s1])
        cp = Counter(_norm(_celle_testo(nodo)))
        manca = cg_ - cp
        in_piu = cp - cg_
        rec.update(
            {
                "tratto": [s0, s1],
                "modo": modo,
                "caratteri": s1 - s0,
                "persi": sum(manca.values()),
                "in_piu_uscita": sum(in_piu.values()),
                "differenza_grezzo_meno_celle": dict(manca),
                "differenza_celle_meno_grezzo": dict(in_piu),
                "esito": "multinsieme uguale" if not manca and not in_piu else "multinsieme diverso",
            }
        )
        tab_esiti.append(rec)
        tab_tratti.append((s0, s1, manca))
        escludi.add(nodo["id"])
    u = fai_uscita(escludi)
    tu, B = u.parole()
    pre_g, pre_u = set(), set()
    if opz.get("PS", True):
        for v in spostati:
            n = _norm(v["testo"] if isinstance(v, dict) else str(v))
            if not n:
                continue
            dv, pg = _dove_pagina(v.get("dove") if isinstance(v, dict) else None)
            pt = reg_sca.punto(Unita(n, None, "spostato", dv)) if getattr(reg_sca, "punto", None) else None
            L = len(n)
            k = A.find(n)
            while k >= 0:
                buono = (
                    (pg is None or _pagina_grezzo(g, k) == pg)
                    and (not isinstance(pt, tuple) or pt[0] <= k <= pt[1])
                    and not any(ed[k : k + L])
                    and not any(occupato[k : k + L])
                )
                if buono:
                    pre_g.update(range(k, k + L))
                k = A.find(n, k + (L if buono else 1))
            if dv in u.span_nodo:
                s0, s1 = u.span_nodo[dv]
                kb = B.find(n, s0, s1)
                while kb >= 0:
                    fine_ok = (kb + L == len(B)) or u.inizio_parola[kb + L]
                    if u.inizio_parola[kb] and fine_ok and not any(j in pre_u for j in range(kb, kb + L)):
                        pre_u.update(range(kb, kb + L))
                        break
                    kb = B.find(n, kb + 1, s1)
    if tab_tratti or any(occupato) or pre_g or pre_u:
        idx = [i for i in range(g.n) if not occupato[i] and i not in pre_g]
        A2 = "".join(A[i] for i in idx)
        st = [kk for kk, i in enumerate(idx) if g.inizio_parola[i] or kk == 0 or idx[kk - 1] != i - 1]
        st.append(len(idx))
        t2 = [(st[kk], st[kk + 1]) for kk in range(len(st) - 1)]
        jdx = [j for j in range(len(B)) if j not in pre_u]
        if pre_u:
            B2 = "".join(B[j] for j in jdx)
            sb = [jj for jj, j in enumerate(jdx) if u.inizio_parola[j] or jj == 0 or jdx[jj - 1] != j - 1]
            sb.append(len(jdx))
            tb2 = [(sb[jj], sb[jj + 1]) for jj in range(len(sb) - 1)]
        else:
            B2, tb2 = B, tu
        ma2, mb2, b2a2, troppo = allinea(A2, t2, B2, tb2)
        ma = bytearray(g.n)
        for kk, i in enumerate(idx):
            ma[i] = ma2[kk]
        mb = bytearray(len(B))
        b2a = array("i", [-1]) * len(B)
        for jj, j in enumerate(jdx):
            mb[j] = mb2[jj]
            if b2a2[jj] >= 0:
                b2a[j] = idx[b2a2[jj]]
        for s0, s1, _m in tab_tratti:
            for x in range(s0, s1):
                ma[x] = 1
        for x in range(g.n):
            if occupato[x]:
                ma[x] = 1
    else:
        ma, mb, b2a, troppo = allinea(A, tg, B, tu)
    etichette_sciolte = 0
    etichette_riagganciate = 0
    sciolte_seg = {}
    if opz.get("ET", True):
        prov = (interno or {}).get("provenienza") or {}
        tipi_part = {}

        def wt(n):
            tipi_part[n.get("id")] = n.get("tipo")
            for f in n.get("figli") or []:
                wt(f)

        for x in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
            wt(x)
        sp_et = None
        for j in range(len(B)):
            if b2a[j] < 0:
                continue
            seg = u.segmenti[u.seg[j]]
            nid = _nodo_dell_etichetta(seg, (interno or {}).get("profilo_ricerca"))
            if nid is None:
                continue
            if tipi_part.get(nid) not in ETICHETTE_TIPO and not opz.get("L2", True):
                continue
            pv = prov.get(nid)
            if not isinstance(pv, dict) or not pv:
                continue
            ((forma, val),) = list(pv.items())[:1]
            chiave = val if forma == "eId" else "%s:%s" % (forma, val)
            if sp_et is None:
                sp_et = _spazi_punti(g)
            spn = sp_et.get(chiave)
            if spn is None:
                continue
            x = b2a[j]
            if not (spn[0] <= x <= spn[1]):
                b2a[j] = -1
                mb[j] = 0
                ma[x] = 0
                etichette_sciolte += 1
                sciolte_seg.setdefault(u.seg[j], ([], spn))[0].append(j)
        for _sj, (js, spn) in sciolte_seg.items() if opz.get("L2", True) else ():
            js.sort()
            if js != list(range(js[0], js[-1] + 1)):
                continue
            txt = "".join(B[j] for j in js)
            L = len(txt)
            jp = js[0] - 1
            while jp >= 0 and b2a[jp] < 0:
                jp -= 1
            jn = js[-1] + 1
            while jn < len(B) and b2a[jn] < 0:
                jn += 1
            lo = max(spn[0], (b2a[jp] + 1) if jp >= 0 else 0)
            hi = min(spn[1], (b2a[jn] - 1) if jn < len(B) else g.n - 1)
            k = A.find(txt, lo, hi + 1)
            while k >= 0 and k + L - 1 <= hi:
                if not any(ma[k : k + L]) and g.inizio_parola[k] and (k + L >= g.n or g.inizio_parola[k + L]):
                    for d, j in enumerate(js):
                        b2a[j] = k + d
                        mb[j] = 1
                        ma[k + d] = 1
                    etichette_riagganciate += 1
                    break
                k = A.find(txt, k + 1, hi + 1)
    if formule and getattr(g, "principale", False):
        aree_esiti += _formule_confronto(
            g, A, ed, u, B, b2a, mb, interno, formule, reg_sca, reg_app, area_ok, area_sca, area_persi, area_mot
        )
    tab_ok = bytearray(g.n)
    tab_persi = bytearray(g.n)
    for s0, s1, manca in tab_tratti:
        resto = dict(manca)
        for x in range(s1 - 1, s0 - 1, -1):
            c = A[x]
            if resto.get(c, 0) > 0:
                resto[c] -= 1
                tab_persi[x] = 1
            else:
                tab_ok[x] = 1
    occ_app, occ_sca = {}, {}
    mot = [None] * g.n

    def registri(lib):
        ap = _confronta_registro(g, lib, reg_app, occ_app)
        lib2 = bytearray(1 if lib[i] and not ap[i] else 0 for i in range(g.n))
        sc = _confronta_registro(g, lib2, reg_sca, occ_sca, mot)
        return ap, sc

    libero = bytearray(1 if (not ma[i] and not ed[i]) else 0 for i in range(g.n))
    app, sca = registri(libero)
    coperto = bytearray(1 if (app[i] or sca[i] or ed[i]) else 0 for i in range(g.n))
    tolti = filtra_isolati(ma, mb, b2a, coperto=coperto)
    libero_n = bytearray(1 if (not ma[i] and not ed[i] and not app[i] and not sca[i]) else 0 for i in range(g.n))
    app2, sca2 = registri(libero_n)
    app = bytearray(1 if (app[i] or app2[i]) and not ed[i] else 0 for i in range(g.n))
    sca = bytearray(1 if (sca[i] or sca2[i]) and not ed[i] and not app[i] else 0 for i in range(g.n))
    libero = bytearray(1 if (not ma[i] and not ed[i]) else 0 for i in range(g.n))
    libero2 = bytearray(1 if libero[i] and not app[i] else 0 for i in range(g.n))
    perso = bytearray(1 if libero2[i] and not sca[i] else 0 for i in range(g.n))
    brevi = sorted(
        {
            r
            for r, l in reg_sca.per_riga.items()
            if 0 < len(r) < 30 and any(str(x.dove or "").startswith(atto + "/") for x in l)
        },
        key=lambda r: (-len(r), r),
    )
    for i0, i1 in _tratti(perso):
        pezzi = _tassella_pezzi(A[i0:i1], [v for v in brevi if reg_sca.disponibili(v) > 0])
        if pezzi is None:
            continue
        if opz.get("M1", True):
            for i, v in pezzi:
                un = reg_sca.prendi(v, i0 + i) if reg_sca.ammesse(v, i0 + i) else None
                if un is None:
                    continue
                for x in range(i0 + i, i0 + i + len(v)):
                    perso[x] = 0
                    sca[x] = 1
                    if un.motivo is not None:
                        mot[x] = un.motivo
            continue
        serve = Counter(v for _i, v in pezzi)
        if any(reg_sca.disponibili(v) < n for v, n in serve.items()):
            continue
        if (opz.get("VF", True) or opz.get("VZ", True)) and any(not reg_sca.ammesse(v, i0 + i) for i, v in pezzi):
            continue
        for i, v in pezzi:
            un = reg_sca.prendi(v, i0 + i)
            for x in range(i0 + i, i0 + i + len(v)):
                perso[x] = 0
                sca[x] = 1
                if un is not None and un.motivo is not None:
                    mot[x] = un.motivo
    recuperati = _recupero_in_sequenza(A, B, ma, b2a, perso, u.inizio_parola)
    for i in range(g.n):
        if perso[i] and recuperati[i]:
            perso[i] = 0
            ma[i] = 1
    spo = bytearray(g.n)
    spo_senza_uscita, spo_assenti, spo_non_usate = [], [], []
    a2b = {}
    for jb in range(len(b2a)):
        if b2a[jb] >= 0:
            a2b[b2a[jb]] = jb
    for x in list(a2b):
        if app[x] or sca[x]:
            jb = a2b.pop(x)
            b2a[jb] = -1
            mb[jb] = 0
    sciolti = 0
    perso_prima = bytes(perso)
    pagine_voce = {}
    for v in spostati:
        n = _norm(v["testo"] if isinstance(v, dict) else str(v))
        _d, pg = _dove_pagina(v.get("dove") if isinstance(v, dict) else None)
        if pg is None or pagine_voce.get(n, set()) is None:
            pagine_voce[n] = None
        else:
            pagine_voce.setdefault(n, set()).add(pg)
    for n, pagine in pagine_voce.items():
        if not n:
            continue
        k = A.find(n)
        while k >= 0:
            if pagine is not None and _pagina_grezzo(g, k) not in pagine:
                k = A.find(n, k + 1)
                continue
            L = len(n)
            reg = any(app[k : k + L]) or any(sca[k : k + L])
            if not any(ed[k : k + L]) and (
                not reg or (any(perso[k : k + L]) and not all(app[x] or sca[x] for x in range(k, k + L)))
            ):
                for x in range(k, k + L):
                    if app[x] or sca[x]:
                        app[x] = 0
                        sca[x] = 0
                        perso[x] = 1
                        sciolti += 1
                    if ma[x]:
                        ma[x] = 0
                        perso[x] = 1
                        sciolti += 1
                        jb = a2b.pop(x, None)
                        if jb is not None:
                            b2a[jb] = -1
                            mb[jb] = 0
                k = A.find(n, k + len(n))
            else:
                k = A.find(n, k + 1)
    ctx = yield (u, b2a)
    U, BU, occ, mappa = ctx["U"], ctx["BU"], ctx["occ"], ctx["mappa"]
    loc = {mappa[j]: j for j in range(len(mappa))}
    for v in spostati:
        t = v["testo"] if isinstance(v, dict) else str(v)
        dv = v.get("dove") if isinstance(v, dict) else None
        n = _norm(t)
        if not n:
            continue
        if BU.find(n) < 0:
            spo_assenti.append({"dove": dv, "testo": t, "fonte": nome_fonte})
        dv, pg = _dove_pagina(dv)
        cand = []
        k = A.find(n)
        while k >= 0:
            if all(perso[k : k + len(n)]) and (pg is None or _pagina_grezzo(g, k) == pg):
                cand.append(k)
            k = A.find(n, k + 1)
        usata = bool(cand)
        if cand:
            kb = None
            if dv in U.span_nodo:
                s0, s1 = U.span_nodo[dv]
                kb = _trova_libero_occ(BU, n, occ, U.inizio_parola, s0, s1, s0)
            if kb is None and not opz.get("B1"):
                kb = _trova_libero_occ(BU, n, occ, U.inizio_parola, 0, len(BU), None)
            if kb is None:
                spo_senza_uscita.append(
                    {"dove": dv, "testo": t, "posizione": g.posizione(cand[0]), "fonte": nome_fonte}
                )
            else:

                def distanza(k):
                    pa = k - 1
                    while pa >= 0 and pa not in a2b:
                        pa -= 1
                    ob = mappa[a2b[pa]] if pa >= 0 else 0
                    return (abs(kb - ob), 0 if any(perso_prima[k : k + len(n)]) else 1)

                k = min(cand, key=distanza)
                for d in range(len(n)):
                    perso[k + d] = 0
                    spo[k + d] = 1
                    occ[kb + d] = 1
                    jl = loc.get(kb + d)
                    if jl is not None:
                        b2a[jl] = k + d
                        a2b[k + d] = jl
        if not usata:
            spo_non_usate.append({"dove": dv, "testo": t, "fonte": nome_fonte})
    if any(spo) or sciolti or opz.get("RS", True):
        recuperati = _recupero_in_sequenza(A, B, ma, b2a, perso, u.inizio_parola)
        for i in range(g.n):
            if perso[i] and recuperati[i]:
                perso[i] = 0
                ma[i] = 1
    for x in range(g.n):
        if tab_ok[x] or tab_persi[x]:
            app[x] = 0
            sca[x] = 0
            spo[x] = 0
            ma[x] = 1 if tab_ok[x] else 0
            perso[x] = 1 if tab_persi[x] else 0
        if area_ok[x] or area_sca[x] or area_app[x] or area_persi[x]:
            spo[x] = 0
            ma[x] = 1 if area_ok[x] else 0
            app[x] = 1 if area_app[x] else 0
            sca[x] = 1 if area_sca[x] else 0
            perso[x] = 1 if area_persi[x] else 0
            if area_sca[x]:
                mot[x] = area_mot.get(x)
    if opz.get("L3", True):
        for x in range(g.n):
            if sca[x] and not ed[x] and mot[x] is None:
                sca[x] = 0
                perso[x] = 1
    cor, corr_rec = _copri_correzioni(g, A, ed, perso, opz.get("_correzioni") or [], nome_fonte)
    if getattr(g, "ocr", False) and opz.get("OCR", True):
        g.ocr_tabelle = _tabelle_ocr(g, u, mb, b2a, perso, ed, simili=False)
        g.ocr_tollerati = []
    perdite = []
    i = 0
    zone = g.zone + [(g.n, "")]
    while i < g.n:
        if perso[i]:
            j = i
            pos_i = g.posizione(i)
            while j < g.n and (perso[j] or (ed[j] and j + 1 < g.n and perso[j + 1])):
                if opz.get("M2", True) and perso[j] and j > i and g.posizione(j) != pos_i:
                    break
                j += 1
            L = sum(perso[i:j])
            z = [nome for st, nome in zone if st <= i][-1] if zone and zone[0][0] <= i else ""
            perdite.append(
                {
                    "inizio": i,
                    "fine": j,
                    "lunghezza": L,
                    "posizione": g.posizione(i),
                    "zona": z,
                    "estratto": g.estratto(i, j),
                    "fonte": nome_fonte,
                    "norm": A[i:j],
                }
            )
            i = j
        else:
            i += 1
    per_motivo = Counter()
    senza_motivo = []
    for x in range(g.n):
        if sca[x] and not ed[x]:
            per_motivo[mot[x] if mot[x] is not None else "(senza motivo)"] += 1
            if mot[x] is None:
                if senza_motivo and senza_motivo[-1][1] == x:
                    senza_motivo[-1][1] = x + 1
                else:
                    senza_motivo.append([x, x + 1])
    senza_motivo = [
        {
            "anomalia": "scartato senza motivo",
            "fonte": nome_fonte,
            "posizione": g.posizione(i),
            "lunghezza": j - i,
            "estratto": g.estratto(i, j),
            "testo": A[i:j],
        }
        for i, j in senza_motivo
    ]
    r = {
        "fonte": nome_fonte,
        "grezzo": path,
        "corpo": g.n - sum(ed),
        "uscita": sum(1 for i in range(g.n) if ma[i] and not ed[i] and not app[i] and not sca[i] and not spo[i]),
        "apparato": sum(app),
        "scartato": sum(sca),
        "spostato": sum(spo),
        "persi": sum(perso),
        "edizione_esclusa": sum(ed0[i] and not fu[i] for i in range(g.n)),
        "fuori_perimetro": sum(fu),
        "uscita_tot": u.n,
        "troppo_grandi": troppo,
        "isolati_tolti": tolti,
        "spostato_sciolti": sciolti,
        "scartato_per_motivo": dict(per_motivo),
        "etichette_sciolte": etichette_sciolte,
        "etichette_riagganciate": etichette_riagganciate,
        "scartato_senza_motivo": senza_motivo,
        "corretto_dalla_gazzetta": sum(cor),
        "correzioni_gazzetta": corr_rec,
    }
    diag = {
        "perdite": perdite,
        "tabelle": tab_esiti,
        "aree_pdf": aree_esiti,
        "spo_senza_uscita": spo_senza_uscita,
        "spo_assenti": spo_assenti,
        "spo_non_usate": spo_non_usate,
        "g": g,
        "u": u,
        "b2a": b2a,
        "ma": ma,
        "B": B,
        "app": app,
        "sca": sca,
        "spo": spo,
        "perso": perso,
        "mot": mot,
        "ed": ed,
    }
    yield r, diag


def _tf_flat(v):
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return " ".join(_tf_flat(x) for x in v)
    return "" if v is None else json.dumps(v, ensure_ascii=False)


def _tf_differenze(pub, interno, gruppi):
    N = {}

    def w(n):
        N[n.get("id")] = n
        for f in n.get("figli") or []:
            w(f)

    for x in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
        w(x)
    atto = pub.get("id")
    regs = [
        (
            "_interno",
            interno.get("testo_fonte") or {},
            interno.get("scartato") or [],
            interno.get("spostato") or [],
            interno.get("apparato") or {},
        )
    ]
    for gi, gr in enumerate(gruppi):
        r = gr["registri"]
        regs.append(
            (
                "altre_fonti[%d]" % gr["voci"][0],
                r.get("testo_fonte") or {},
                list(r.get("scartato") or []) + list(interno.get("scartato") or []),
                r.get("spostato") or [],
                r.get("apparato") or [],
            )
        )
    out = []
    for org, tf, sca, spo, app in regs:
        for nid, campi in tf.items():
            n = N.get(nid)
            if n is None:
                continue
            for campo, val in campi.items():
                b = _norm(_tf_flat(n.get(campo)))
                if not b:
                    continue
                a = _norm(_tf_flat(val))
                if a == b:
                    continue
                sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
                for op, i0, i1, j0, j1 in sm.get_opcodes():
                    if op not in ("delete", "replace"):
                        continue
                    t = a[i0:i1]
                    dich = None
                    for nome_reg, lista in (("scartato", sca), ("spostato", spo)):
                        for x in lista:
                            if (
                                isinstance(x, dict)
                                and _dove_pagina(x.get("dove"))[0] == nid
                                and t in _norm(x.get("testo") or "")
                            ):
                                dich = {
                                    "registro": nome_reg,
                                    "motivo": x.get("motivo"),
                                    "testo": str(x.get("testo"))[:120],
                                }
                                break
                        if dich:
                            break
                    if dich is None:
                        corto = nid[len(atto) + 1 :] if nid.startswith(str(atto) + "/") else nid
                        app_l = app if isinstance(app, list) else [app]
                        for ap in app_l:
                            if isinstance(ap, dict):
                                for k, v in ap.items():
                                    if (k == corto or corto.startswith(k + "/")) and t in _norm(" ".join(_testi(v))):
                                        dich = {"registro": "apparato", "chiave": k}
                    out.append(
                        {
                            "origine": org,
                            "id": nid,
                            "campo": campo,
                            "testo_fonte_in_piu": t,
                            "pubblicato": b[j0:j1],
                            "dichiarato": dich,
                        }
                    )
    return out


def _tdi_esito(dich, base, aree_tot, lette, fonti, pub):
    voci, bl = [], []
    if not dich:
        return voci, bl
    nodi = {}

    def w(n):
        nodi[n.get("id")] = n
        for f in n.get("figli") or []:
            w(f)

    for x in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
        w(x)

    def cella(n, r, c):
        try:
            v = (n.get("celle") or [])[r][c]
        except (IndexError, TypeError):
            return None
        return v.get("testo") if isinstance(v, dict) else v

    cartella = fonti.get("allegati_grafici")
    for it, a in enumerate(dich):
        ia = base + it
        v = {"dove": a["dove"], "fileref": a["fileref"], "area": ia}
        let = lette.get(ia) or []
        v["letta"] = len(let)
        if let:
            v["p_img_cnt"], v["p_celle"], v["note_in_calce"] = let[0]["p"], let[0]["celle"], let[0]["note"]
        if len(let) > 1:
            bl.append(
                {
                    "tipo": "tabella da immagine letta piu' volte",
                    "dove": a["dove"],
                    "fileref": a["fileref"],
                    "volte": len(let),
                }
            )
        for x in aree_tot:
            if ia in (x.get("aree") or []) or x.get("area") == ia:
                if x.get("anomalia"):
                    bl.append(
                        {"tipo": "tabella da immagine: " + x["anomalia"], "dove": a["dove"], "fileref": a["fileref"]}
                    )
                else:
                    v["confronto"] = {
                        k: x.get(k)
                        for k in (
                            "caratteri_grezzo",
                            "caratteri_uscita",
                            "persi",
                            "scartato",
                            "apparato",
                            "differenza_grezzo_meno_uscita",
                            "differenza_uscita_meno_grezzo",
                        )
                        if k in x
                    }
        ric = a.get("ricostruzione") or {}
        if not cartella:
            v["ricostruzione"] = "non verificata (fonti senza «allegati_grafici»)"
        else:
            p = os.path.join(cartella, str(ric.get("file")))
            if not os.path.exists(p):
                v["ricostruzione"] = "assente"
                bl.append({"tipo": "tabella da immagine: ricostruzione assente", "dove": a["dove"], "file": p})
            elif hashlib.sha256(open(p, "rb").read()).hexdigest() != ric.get("sha256"):
                v["ricostruzione"] = "sha256 diverso"
                bl.append(
                    {
                        "tipo": "tabella da immagine: ricostruzione con sha256 diverso",
                        "dove": a["dove"],
                        "file": p,
                        "dichiarato": ric.get("sha256"),
                    }
                )
            else:
                v["ricostruzione"] = "verificata"
        n = nodi.get((a["dove"] or [None])[0]) or {}
        disc = a.get("discordi") or []
        ok = 0
        for d in disc:
            f = _norm(str(d.get("formex") or ""))
            try:
                r_, c_ = int(d.get("riga")), int(d.get("colonna"))
            except (TypeError, ValueError):
                continue
            if any(isinstance(x, str) and _norm(x) == f for x in (cella(n, r_ - 1, c_ - 1), cella(n, r_, c_))):
                ok += 1
        v["discordi"] = len(disc)
        v["discordi_uguali_alla_cella"] = ok
        voci.append(v)
    return voci, bl


_RE_APOSTROFO_ACCENTO = re.compile(r"(?<=[aeiouAEIOU])['’](?=[^\w]|$)")
RE_TRONCO_R = re.compile(
    r"(?:\b(?:di cui |previst[oiae] |indicat[oiae] |richiamat[oiae] )?"
    r"(?:all'|all’|al|alla|alle|ai|agli|dell'|dell’|del|della|delle|dei|degli|dall'|dall’|dal|dalla|"
    r"nell'|nell’|nel|nella|sull'|sull’|sul|sulla)\s*)"
    r"\b(articol[oi]|art\.|comm[ai]|letter[ae]|numer[oi]|allegat[oi]|capo|titolo|paragraf[oi]|punt[oi])"
    r"\s*[.,;:]?\s*$",
    re.I,
)
CHIAVI_LACUNA = (
    "segnale",
    "testo_akn",
    "testo_prescritto",
    "testo_aggiunto",
    "lettere",
    "commi_riuniti",
    "paragrafi_ripetuti",
    "atto_modificante",
    "seconda_fonte",
)
TESSERACT = os.environ.get("TESSERACT_BIN", "tesseract")
TESSDATA = os.environ.get("TESSDATA_DIR", "tessdata")
_ocr_cache = {}


def _piatto(t):
    t = "".join(ch for ch in unicodedata.normalize("NFKD", str(t or "")) if not unicodedata.combining(ch))
    t = _RE_APOSTROFO_ACCENTO.sub("", t).replace("’", "'")
    return "".join(t.split())


def _testo_el(el):
    out = []

    def w(e, radice):
        if isinstance(e.tag, str) and _ln(e) in AKN_NOTE:
            if e.tail and not radice:
                out.append(e.tail)
            return
        if isinstance(e.tag, str) and e.text:
            out.append(e.text)
        for c in e:
            w(c, False)
        if e.tail and not radice:
            out.append(e.tail)

    w(el, True)
    return " ".join("".join(out).split())


def _el_eid(root, eid):
    return [e for e in root.iter() if isinstance(e.tag, str) and e.get("eId") == eid]


def _cerca(T, s, approssimata):
    if not s:
        return 0, 1.0
    k = T.find(s)
    if k >= 0:
        return k, 1.0
    if not approssimata or len(s) < 8:
        return -1, 0.0
    sm = difflib.SequenceMatcher(None, T, s, autojunk=False)
    best, bk = 0.0, -1
    for a, b, n in sm.get_matching_blocks():
        if n < 4:
            continue
        st = max(0, a - b)
        for d in (-3, -2, -1, 0, 1, 2, 3):
            w = T[max(0, st + d) : st + d + len(s)]
            r = difflib.SequenceMatcher(None, w, s, autojunk=False).ratio()
            if r > best:
                best, bk = r, max(0, st + d)
    return (bk, best) if best >= 0.9 else (-1, best)


def _ocr_pagina(path, n, fonti):
    sha = _sha_file(path)
    k = (sha, n)
    if k in _ocr_cache:
        return _ocr_cache[k]
    import subprocess
    import tempfile

    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(path)
    img = doc[n - 1].render(scale=300 / 72).to_pil()
    d = tempfile.mkdtemp(prefix="v11r_ocr_")
    f = os.path.join(d, "p.png")
    img.save(f)
    o = subprocess.run(
        [
            fonti.get("tesseract") or TESSERACT,
            f,
            "stdout",
            "-l",
            "ita",
            "--psm",
            "3",
            "--dpi",
            "300",
            "--tessdata-dir",
            fonti.get("tessdata") or TESSDATA,
        ],
        capture_output=True,
        text=True,
    )
    try:
        os.remove(f)
        os.rmdir(d)
    except OSError:
        pass
    if o.returncode != 0:
        raise ValueError("tesseract: %s" % o.stderr[-200:])
    _ocr_cache[k] = o.stdout
    return o.stdout


def _nodo_e_padre(pub):
    nodi = {}

    def w(n, p):
        nodi[n.get("id")] = (n, p)
        for f in n.get("figli") or []:
            w(f, n)

    for x in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
        w(x, None)
    return nodi


def _file_del_nodo(pub, interno, nid, fonti):
    best = None
    for v in interno.get("altre_fonti") or []:
        if v.get("parte") != "tutto":
            continue
        for d in v.get("dove") or []:
            if _id_dentro(nid, d) and (best is None or len(d) > len(best[0])):
                best = (d, v)
    if best:
        v = best[1]
        p = _file_altra_fonte(fonti, v["file"], v["sha256"])
        el, _f = _elemento_altra_fonte(_radice(p), v["nel_file"])
        return p, el
    s = pub["sorgente"]
    p = trova_akn(fonti["akn_cache"], s["codice_redazionale"], sha_primaria(s, interno))
    if not p:
        raise FileNotFoundError("AKN della sorgente non trovato")
    return p, _radice(p)


def _eid_comma(chiave):
    parti = chiave.split("/")
    art = parti[0].replace("art-", "art_", 1)
    co = parti[-1].replace("co-", "para_", 1)
    return art, co


def _lacune_esito(pub, interno, fonti):
    dich = interno.get("lacune_recuperate") or {}
    voci, bl = [], []
    if not dich:
        return voci, bl
    atto = pub["id"]
    nodi = _nodo_e_padre(pub)
    sca = list(interno.get("scartato") or []) + [
        x for v in interno.get("altre_fonti") or [] for x in ((v.get("registri") or {}).get("scartato") or [])
    ]
    note = {str(e.get("partizione")) for e in interno.get("note_fonte") or [] if isinstance(e, dict)}
    for chiave, v in dich.items():
        for k in CHIAVI_LACUNA:
            if k not in v:
                raise KeyError("lacune_recuperate[%s]: manca la chiave %s" % (chiave, k))
        nid = "%s/%s" % (atto, chiave)
        es = {"chiave": chiave, "id": nid, "controlli": {}, "problemi": []}
        P = es["problemi"]
        C = es["controlli"]
        riuniti = [
            (str(r.get("etichetta") or "") + " " + str(r.get("testo") or "")).strip() for r in v["commi_riuniti"]
        ]
        lettere = [(str(l.get("lettera") or ""), str(l.get("testo") or "")) for l in v["lettere"]]
        coda_testo = " ".join(riuniti + ([v["testo_aggiunto"]] if v["testo_aggiunto"] else []))
        coda = _norm(coda_testo + " " + " ".join(a + " " + b for a, b in lettere))
        if not coda:
            P.append("nessuna parte aggiunta (testo_aggiunto, commi_riuniti e lettere vuoti)")
        n, _p = nodi.get(nid, (None, None))
        if n is None:
            P.append("partizione assente nel pubblicato")
        else:
            atteso = v["testo_akn"] + " " + " ".join(riuniti) + v["testo_aggiunto"]
            C["testo_pubblicato"] = _piatto(n.get("testo")) == _piatto(atteso)
            if not C["testo_pubblicato"]:
                P.append("testo pubblicato diverso da testo_akn + commi_riuniti + testo_aggiunto")
            figli = n.get("figli") or []
            ok_f = len(figli) == len(lettere)
            for f, (a, b) in zip(figli, lettere):
                if (
                    _norm(f.get("etichetta") or f.get("num")) != _norm(a)
                    or _piatto(f.get("testo")) != _piatto(b)
                    or f.get("figli")
                ):
                    ok_f = False
            C["lettere_pubblicate"] = ok_f
            if not ok_f:
                P.append(
                    "figli pubblicati diversi dalle lettere dichiarate (%d figli, %d lettere)"
                    % (len(figli), len(lettere))
                )
        ta = v["testo_akn"].rstrip()
        f2 = bool(RE_TRONCO_R.search(ta))
        f3 = not re.search(r"[.;:,!?…][\"'”»)]*$", ta)
        C["segnale"] = "F2" if f2 else ("F3" if f3 else None)
        if not (f2 or f3):
            P.append("testo_akn senza segnale F2/F3 (finisce con punteggiatura e senza rinvio troncato)")
        try:
            pa, el = _file_del_nodo(pub, interno, nid, fonti)
            art, co = _eid_comma(chiave)
            ea = [e for e in el.iter() if isinstance(e.tag, str) and (e.get("eId") or "") == art]
            ta_el = _norm(" ".join(_testo_el(e) for e in ea))
            ec = [
                e for x in ea for e in x.iter() if isinstance(e.tag, str) and (e.get("eId") or "").endswith("__" + co)
            ]
            if not ec:
                num_co = co.split("para_", 1)[-1]
                ec = [
                    e
                    for x in ea
                    for e in x.iter()
                    if isinstance(e.tag, str)
                    and _ln(e) == "paragraph"
                    and not e.get("eId")
                    and re.match(r"^\s*%s\s*\." % re.escape(num_co), _testo_el(e))
                ]
                C["comma_senza_eId"] = bool(ec)
            tc = _norm(" ".join(_testo_el(e) for e in ec))
            C["akn_file"] = os.path.basename(pa)
            C["testo_akn_nel_comma"] = bool(tc) and _norm(v["testo_akn"]) in tc
            if not C["testo_akn_nel_comma"]:
                P.append("testo_akn non sta nel comma %s__%s di %s" % (art, co, os.path.basename(pa)))
            for r in riuniti:
                if _norm(r) not in ta_el:
                    P.append("comma riunito non nell'articolo dell'AKN: %s" % r[:60])
            agg = _norm(v["testo_aggiunto"] + " " + " ".join(a + " " + b for a, b in lettere))
            C["coda_assente_nell_akn"] = not (agg and (_norm(v["testo_akn"]) + agg) in ta_el)
            if not C["coda_assente_nell_akn"]:
                P.append("la parte aggiunta c'e' gia' nell'AKN dopo testo_akn: nessuna lacuna")
        except (FileNotFoundError, ValueError) as e:
            P.append("AKN della partizione: %s" % e)
        for t in v["paragrafi_ripetuti"]:
            ok = any(
                x.get("motivo") == "sostituito_da_altra_fonte"
                and _norm(x.get("testo")) == _norm(t)
                and _id_dentro(str(x.get("dove") or ""), nid)
                for x in sca
            )
            if not ok:
                P.append("paragrafo ripetuto «%s» non in scartato (sostituito_da_altra_fonte, nel punto)" % t)
            if _norm(t) not in _norm(v["testo_akn"]):
                P.append("paragrafo ripetuto «%s»: non ripete parole del comma" % t)
        if nid in note or chiave in note:
            P.append("note_fonte ancora presente sulla partizione")
        am = v["atto_modificante"]
        pres = _norm(v["testo_prescritto"])
        fin = None
        for cand in (coda, _norm(coda_testo)):
            if cand and pres.endswith(cand):
                fin = cand
                break
        C["coda_in_fondo_al_prescritto"] = fin is not None
        if fin is None:
            P.append("testo_prescritto non finisce con commi_riuniti + testo_aggiunto (+ lettere)")
            fin = _norm(coda_testo)
        prima = pres[: len(pres) - len(fin)]
        acc = 0
        parole = [_norm(x) for x in re.findall(r"[^\W_]+", v["testo_prescritto"]) if _norm(x)]
        while parole and acc < len(fin):
            acc += len(parole.pop())
        if acc == len(fin) and prima.endswith("".join(parole[-10:])):
            ctx, C["contesto"] = "".join(parole[-10:]), "10 parole"
        else:
            ctx, C["contesto"] = prima[-40:], "40 caratteri (la coda non comincia a confine di parola)"
        bersaglio = ctx + coda
        es["bersaglio"] = bersaglio[:300]
        try:
            pm = _file_altra_fonte(fonti, am["file"], am["sha256"])
            els = _el_eid(_radice(pm), am["eId"])
            if len(els) != 1:
                raise ValueError("eId %s: %d elementi" % (am["eId"], len(els)))
            tm = _testo_el(els[0])
            if am.get("tipo") == "testo":
                C["prescritto_nell_atto_modificante"] = pres in _norm(tm)
                C["coda_nell_atto_modificante"] = bersaglio in _norm(tm)
            elif am.get("tipo") == "sostituzione_parole":
                coppie = re.findall(
                    r"parole:?\s*[«\"“](.+?)[»\"”]\s*sono\s+sostituite\s+dall[ae]\s+seguent[ie]:?\s*"
                    r"[«\"“](.+?)[»\"”]",
                    tm,
                )
                cod0 = pub["sorgente"]["codice_redazionale"]
                vp = None
                for d in fonti["akn_cache"]:
                    q = os.path.join(d, "%s_%s.xml" % (cod0, am.get("versione_precedente")))
                    if os.path.exists(q):
                        vp = q
                        break
                if vp is None:
                    raise FileNotFoundError(
                        "versione precedente %s_%s.xml assente" % (cod0, am.get("versione_precedente"))
                    )
                art, co = _eid_comma(chiave)
                ec = _el_eid(_radice(vp), art + "__" + co)
                if len(ec) != 1:
                    raise ValueError("versione precedente: comma %s__%s: %d elementi" % (art, co, len(ec)))
                tprec = re.sub(r"^\s*\d+[\w-]*\s*\.\s*", "", _testo_el(ec[0]))
                ris = None
                for old, new in coppie:
                    if " ".join(old.split()) in tprec:
                        ris = tprec.replace(" ".join(old.split()), " ".join(new.split()), 1)
                        break
                C["versione_precedente"] = {"file": os.path.basename(vp), "sha256": _sha_file(vp), "comma": tprec[:200]}
                C["sostituzione"] = [list(x) for x in coppie[:3]]
                C["testo_sostituito"] = ris
                C["prescritto_nell_atto_modificante"] = ris is not None and _piatto(ris) == _piatto(
                    v["testo_prescritto"]
                )
                C["coda_nell_atto_modificante"] = ris is not None and bersaglio in _norm(ris)
            else:
                raise ValueError("tipo di atto_modificante sconosciuto: %r" % am.get("tipo"))
            base_t = C.get("testo_sostituito") if am.get("tipo") == "sostituzione_parole" else tm
            ultimo = lettere[-1][1] if lettere else (v["testo_aggiunto"] or (riuniti[-1] if riuniti else ""))
            pt, pu = _piatto(base_t or ""), _piatto(ultimo)
            kk = pt.find(_piatto(v["testo_prescritto"])[-40:]) if not lettere else -1
            if lettere:
                kk = pt.find(pu)
                fine_u = kk + len(pu) if kk >= 0 else -1
            else:
                fine_u = kk + len(_piatto(v["testo_prescritto"])[-40:]) if kk >= 0 else -1
            seguito = pt[fine_u : fine_u + 12] if fine_u >= 0 else ""
            C["dopo_la_coda_nell_atto_modificante"] = seguito
            if re.match(r"[a-z]{1,2}(?:-?(?:bis|ter|quater))?\)", seguito):
                P.append(
                    "nell'atto modificante, dopo l'ultima parte recuperata, segue un'altra lettera («%s»)" % seguito
                )
            if not C["prescritto_nell_atto_modificante"]:
                P.append("testo_prescritto non e' quello dell'atto modificante (%s, %s)" % (am["file"], am["eId"]))
            if not C["coda_nell_atto_modificante"]:
                P.append("parti aggiunte (col contesto) non contigue nel testo dell'atto modificante")
        except (FileNotFoundError, ValueError, KeyError) as e:
            P.append("atto modificante: %s" % e)
        sf = v["seconda_fonte"]
        try:
            rad = sf["radice"]
            if rad == "source_raw":
                cart = [fonti["source_raw"]]
            elif rad == "gazzetta_pdf":
                cart = list(fonti.get("gazzetta_pdf") or fonti.get("pdf_gu") or [])
            else:
                raise ValueError("radice sconosciuta %r" % rad)
            ps = [os.path.join(c, sf["file"]) for c in cart if os.path.exists(os.path.join(c, sf["file"]))]
            if not ps:
                raise FileNotFoundError("%s non trovato in %s" % (sf["file"], cart))
            if _sha_file(ps[0]) != sf["sha256"]:
                raise ValueError("sha256 di %s diverso" % sf["file"])
            pag = [int(x) for x in sf["pagine"]]
            if sf.get("lettura") == "testo":
                T = _norm(" ".join(t for _n, t in pagine_pdf(ps[0], pag)))
                approx = False
            elif sf.get("lettura") == "ocr":
                T = _norm(" ".join(_ocr_pagina(ps[0], x, fonti) for x in pag))
                approx = True
            else:
                raise ValueError("lettura sconosciuta %r" % sf.get("lettura"))
            k, r = _cerca(T, bersaglio, approx)
            volte = T.count(bersaglio) if r == 1.0 else (1 if k >= 0 else 0)
            C["seconda_fonte"] = {
                "trovata": k >= 0,
                "rapporto": round(r, 3),
                "caratteri_pagine": len(T),
                "lettura": sf.get("lettura"),
                "riscontri": volte,
            }
            if k < 0:
                P.append("parti aggiunte (col contesto) non trovate nelle pagine %s di %s" % (pag, sf["file"]))
            elif volte > 1:
                P.append(
                    "parti aggiunte (col contesto) trovate %d volte nelle pagine %s: riscontro non unico" % (volte, pag)
                )
        except (FileNotFoundError, ValueError, KeyError, IndexError) as e:
            P.append("seconda fonte: %s" % e)
        es["esito"] = "verificata" if not P else "non verificata"
        voci.append(es)
        if P:
            bl.append({"tipo": "lacuna recuperata non verificata", "dove": nid, "problemi": P[:10]})
    return voci, bl


def _copri_correzioni(g, A, ed, perso, correzioni, nome_fonte):
    from collections import Counter

    corr_rec = []
    cor = bytearray(g.n)
    for cv in correzioni:
        na = cv["norm_akn"]
        occ_k = []
        k = A.find(na) if na else -1
        while k >= 0:
            if not any(ed[k : k + len(na)]):
                occ_k.append(k)
            k = A.find(na, k + 1)
        rec = {"n": cv["n"], "fonte": nome_fonte, "occorrenze": len(occ_k), "coperti": 0, "persi_nel_tratto": None}
        if occ_k and cv["statica_ok"]:
            k = next((x for x in occ_k if any(perso[x : x + len(na)])), occ_k[0])
            rec["posizione"] = g.posizione(k)
            resto = Counter(cv["tolti"])
            for x in range(k, k + len(na)):
                if perso[x] and resto.get(A[x], 0) > 0:
                    resto[A[x]] -= 1
                    perso[x] = 0
                    cor[x] = 1
                    rec["coperti"] += 1
            rec["persi_nel_tratto"] = sum(perso[k : k + len(na)])
            rec["tolti_non_usati"] = sum(v for v in resto.values() if v > 0)
        corr_rec.append(rec)
    return cor, corr_rec


def _applica_modifiche(t, modifiche):
    P = []
    out = str(t)
    for m in modifiche or []:
        if not isinstance(m, (list, tuple)) or len(m) != 2:
            P.append("modifica non valida %r" % (m,))
            continue
        a, b = str(m[0]), str(m[1])
        n = out.count(a)
        if n != 1:
            P.append("«%s» compare %d volte (attesa 1)" % (a, n))
            continue
        out = out.replace(a, b, 1)
    return out, P


def _pubblicato_del_nodo(n, nuova, sep):
    def forme(x):
        if x is None:
            return [""]
        t = str(x.get("testo") or "")
        et = [str(x.get("etichetta") or "")]
        if x.get("num") not in (None, ""):
            et += [str(x.get("num")) + ")", str(x.get("num"))]
        return [e + " " + t for e in et] + [t]

    out = []
    for a in forme(n):
        if nuova is None:
            out.append(a)
        else:
            for b in forme(nuova):
                out.append(a + str(sep or "") + b)
    return out


def _correzioni_statiche(pub, interno, fonti):
    from collections import Counter

    dich = interno.get("correzioni_dalla_gazzetta") or []
    voci = []
    if not isinstance(dich, list):
        return [
            {
                "n": 0,
                "id": None,
                "problemi": ["correzioni_dalla_gazzetta non e' una lista"],
                "_norm_akn": "",
                "_tolti": {},
            }
        ]
    nodi = _nodo_e_padre(pub)
    vs = [e for e in (interno.get("voci_separate") or []) if isinstance(e, dict)]
    for i, c in enumerate(dich):
        P = []
        c = c if isinstance(c, dict) else {}
        nid, ta, tt = c.get("id"), str(c.get("testo_akn") or ""), str(c.get("testo") or "")
        v = {"n": i, "id": nid, "testo_akn": ta, "testo": tt, "modifiche": c.get("modifiche")}
        for k in ("id", "testo_akn", "testo", "modifiche", "gazzetta"):
            if not c.get(k):
                P.append("manca la chiave %s" % k)
        ottenuto, pm = _applica_modifiche(ta, c.get("modifiche"))
        P += pm
        v["modifiche_danno_testo"] = ottenuto == tt
        if not pm and ottenuto != tt:
            P.append("le modifiche applicate a testo_akn non danno testo («%s»)" % ottenuto[:120])
        n, _p = nodi.get(nid, (None, None))
        if n is None:
            P.append("nodo assente nel pubblicato")
        else:
            sep_v = [e for e in vs if e.get("id") == nid]
            nuova = nodi.get(sep_v[0].get("nuova"), (None, None))[0] if sep_v else None
            if sep_v and nuova is None:
                P.append("voce separata dichiarata ma la nuova (%s) non e' nel pubblicato" % sep_v[0].get("nuova"))
            cand = _pubblicato_del_nodo(n, nuova, sep_v[0].get("separatore") if sep_v else "")
            tfv = sep_v[0].get("testo_fonte") if sep_v else None
            if isinstance(tfv, str) and tfv.strip():
                cand += [x[: len(x) - len(str(n.get("testo") or ""))] + tfv for x in _pubblicato_del_nodo(n, None, "")]
            v["voce_separata"] = sep_v[0].get("nuova") if sep_v else None
            if _piatto(tt) not in {_piatto(x) for x in cand}:
                P.append("il nodo non pubblica testo (pubblicato: «%s»)" % _breve_ws(cand[0], 160))
        gz = c.get("gazzetta") or {}
        try:
            rad = gz.get("radice")
            if rad != "gazzetta_pdf":
                raise ValueError("radice %r (attesa gazzetta_pdf)" % rad)
            cart = list(fonti.get("gazzetta_pdf") or fonti.get("pdf_gu") or [])
            if isinstance(cart, str):
                cart = [cart]
            ps = [os.path.join(x, gz["file"]) for x in cart if os.path.exists(os.path.join(x, gz["file"]))]
            if not ps:
                raise PdfAssente("%s non trovato in %s" % (gz.get("file"), cart))
            if _sha_file(ps[0]) != gz.get("sha256"):
                raise ValueError("sha256 di %s diverso" % gz.get("file"))
            pag = [int(x) for x in gz.get("pagine") or []]
            if not pag:
                raise ValueError("pagine non dichiarate")
            T = _norm(" ".join(t for _n, t in pagine_pdf(ps[0], pag)))
            lettura = "testo"
            if _norm(tt) not in T:
                T2 = _norm(" ".join(_ocr_pagina(ps[0], x, fonti) for x in pag))
                if _norm(tt) in T2:
                    T, lettura = T2, "ocr"
            volte = T.count(_norm(tt)) if tt else 0
            v["gazzetta"] = {
                "file": gz.get("file"),
                "pagine": pag,
                "lettura": lettura,
                "riscontri": volte,
                "caratteri_pagine": len(T),
            }
            if volte == 0:
                P.append("testo non trovato nelle pagine %s della Gazzetta" % pag)
        except PdfAssente as e:
            pdf_assente(e)
        except (FileNotFoundError, ValueError, KeyError, IndexError, TypeError) as e:
            P.append("Gazzetta: %s" % e)
        v["problemi"] = P
        v["_norm_akn"] = _norm(ta)
        v["_tolti"] = dict(Counter(_norm(ta)) - Counter(_norm(tt)))
        v["_aggiunti"] = dict(Counter(_norm(tt)) - Counter(_norm(ta)))
        voci.append(v)
    return voci


def _breve_ws(t, n):
    t = " ".join(str(t or "").split())
    return t if len(t) <= n else t[: n - 1] + "…"


def _correzioni_esito(voci, risultati, nodi_piu):
    out, bl = [], []
    for v in voci:
        P = list(v["problemi"])
        recs = [x for r in risultati for x in (r.get("correzioni_gazzetta") or []) if x["n"] == v["n"]]
        trov = [x for x in recs if x["occorrenze"]]
        if not trov:
            P.append("testo_akn non trovato nel grezzo dell'AKN")
        elif not v["problemi"]:
            x = trov[0]
            if x.get("persi_nel_tratto"):
                P.append("%d caratteri persi restano nel tratto di testo_akn" % x["persi_nel_tratto"])
        e = {k: x for k, x in v.items() if not k.startswith("_") and k != "problemi"}
        e["tolti"] = sum(v["_tolti"].values())
        e["aggiunti"] = sum(v["_aggiunti"].values())
        e["grezzo"] = [
            {
                k: x.get(k)
                for k in ("fonte", "occorrenze", "posizione", "coperti", "persi_nel_tratto", "tolti_non_usati")
            }
            for x in trov
        ]
        e["uscita_senza_riscontro_nel_nodo"] = nodi_piu.get(v["id"], 0) + (
            nodi_piu.get(v.get("voce_separata"), 0) if v.get("voce_separata") else 0
        )
        e["esito"] = "verificata" if not P else "non verificata"
        e["problemi"] = P
        out.append(e)
        if P:
            bl.append({"tipo": "correzione dalla Gazzetta non verificata", "dove": v["id"], "problemi": P[:10]})
    return out, bl


def _testo_cella(x):
    return x.get("testo") if isinstance(x, dict) else x


def _celle_per_contenuto(alln, intestazione, tu):
    want = [_piatto(x) for x in intestazione]
    ptu = _piatto(tu)
    out = []

    def w(n):
        celle = n.get("celle")
        if isinstance(celle, list) and celle and isinstance(celle[0], list):
            if [_piatto(_testo_cella(x)) for x in celle[0]] == want:
                for r, riga in enumerate(celle):
                    for col, x in enumerate(riga if isinstance(riga, list) else []):
                        if _piatto(_testo_cella(x)) == ptu:
                            out.append((n, r, col))
        for f in n.get("figli") or []:
            w(f)

    w(alln)
    return out


def _celle_decise_esito(pub, interno, fonti):
    from collections import Counter

    atf = interno.get("allegati_tu_sul_formex") or {}
    voci, bl = [], []
    if not isinstance(atf, dict):
        return voci, bl
    nodi = _nodo_e_padre(pub)
    tdi = list(interno.get("tabelle_da_immagine") or [])
    zipp = fonti.get("formex_xxxvii")
    for all_k, a in atf.items():
        for i, c in enumerate((a or {}).get("celle_decise") or []):
            P = []
            v = {"allegato": all_k, "n": i, "formex": c.get("formex"), "tu": c.get("tu"), "tolto": c.get("tolto")}
            alln, _ = nodi.get("%s/%s" % (pub["id"], all_k), (None, None))
            tab = None
            v["posizione"] = c.get("posizione")
            intest = c.get("tabella_intestazione")
            if not isinstance(intest, list) or not intest:
                P.append("tabella_intestazione assente o vuota")
            elif alln is None:
                P.append("allegato %s assente nel pubblicato" % all_k)
            else:
                coppie = _celle_per_contenuto(alln, intest, c.get("tu"))
                v["coppie_trovate"] = len(coppie)
                v["cella_trovata"] = [[t.get("id"), r, col] for t, r, col in coppie][:10]
                if len(coppie) == 1:
                    tab = coppie[0][0]
                else:
                    P.append(
                        "tabella con intestazione %s e cella «%s»: %d coppie (tabella, cella) trovate, attesa 1"
                        % (intest, c.get("tu"), len(coppie))
                    )
            v["tabella"] = tab.get("id") if tab else None
            tf, tt = Counter(str(c.get("formex") or "").split()), Counter(str(c.get("tu") or "").split())
            via, nuove = tf - tt, tt - tf
            v["tolte"], v["nuove"] = sorted(via.elements()), sorted(nuove.elements())
            if v["tolte"] != sorted(str(c.get("tolto") or "").split()) or not v["nuove"]:
                P.append(
                    "la differenza Formex/pubblicato non e' la sola sostituzione dichiarata (tolte %s, nuove %s)"
                    % (v["tolte"], v["nuove"])
                )
            prove = [p for p in c.get("prova") or [] if isinstance(p, dict)]
            letture = {str(p.get("lettura")) for p in prove}
            v["letture"] = sorted(letture)
            if len(letture) < 2:
                P.append("meno di due letture OCR nella prova")
            for p in prove:
                for w in v["nuove"]:
                    if _piatto(w) not in _piatto(p.get("testo")):
                        P.append("parola nuova «%s» assente dalla lettura %s" % (w, p.get("lettura")))
            vt = [x for x in tdi if tab is not None and tab.get("id") in (x.get("dove") or [])]
            try:
                if not zipp or not os.path.exists(zipp):
                    raise FileNotFoundError("Formex assente fra le fonti")
                z = zipfile.ZipFile(zipp)
                nome = [nn for nn in z.namelist() if nn.endswith(".xml") and ".doc." not in nn][0]
                root = etree.fromstring(z.read(nome))
                if vt:
                    if _sha_file(zipp) != vt[0]["sha256"]:
                        raise ValueError("sha256 del Formex diverso da quello di tabelle_da_immagine")
                    ie = [x for x in root.iter("INCL.ELEMENT") if x.get("FILEREF") == vt[0]["fileref"]]
                    pp = [" ".join("".join(q.itertext()).split()) for x in ie for q in x.iter("P")]
                    v["formex_in"] = "IMG.CNT %s" % vt[0]["fileref"]
                    pf = _piatto(c.get("formex"))
                    ok = any(_piatto(" ".join(pp[a : a + L])) == pf for L in (1, 2, 3, 4) for a in range(len(pp)))
                else:
                    v["formex_in"] = "testo del Formex"
                    ok = _norm(c.get("formex")) in _norm(" ".join(root.itertext()))
                if not ok:
                    P.append("testo «formex» non trovato in %s" % v["formex_in"])
            except (FileNotFoundError, ValueError, IndexError, zipfile.BadZipFile) as ex:
                P.append("Formex: %s" % ex)
            v["esito"] = "verificata" if not P else "non verificata"
            v["problemi"] = P
            voci.append(v)
            if P:
                bl.append({"tipo": "cella decisa non verificata", "dove": v["tabella"] or all_k, "problemi": P[:10]})
    return voci, bl


OCR_TOLL_MAX = 3
OCR_TOLL_DIFF = 2
OCR_TOLL_SOLO = 1
OCR_TOLL_QUOTA = 0.02
OCR_IN_PIU_MAX = 12
OCR_CACHE = os.environ.get("OCR_CACHE_DIR", "cache_ocr")


def _ocr_pagina_cache(path, n, fonti):
    d = (fonti or {}).get("cache_ocr") or OCR_CACHE
    f = os.path.join(d, "%s_p%04d.txt" % (_sha_file(path), n))
    if os.path.exists(f):
        return open(f, encoding="utf-8").read()
    t = _ocr_pagina(path, n, fonti or {})
    try:
        os.makedirs(d, exist_ok=True)
        tmp = f + ".%d.tmp" % os.getpid()
        open(tmp, "w", encoding="utf-8").write(t)
        os.replace(tmp, f)
    except OSError:
        pass
    return t


def _rx_tollerante(s):
    sost = {"0": "[0Oo]", "O": "[0Oo]", "1": "[1Il]", "5": "[5S]", "8": "[8B]"}
    return "".join(sost.get(c, re.escape(c)) for c in s)


def grezzo_pdf_ocr(path, codice, data_iso, edizione_registro, fonti):
    import pypdfium2 as pdfium

    npag = len(pdfium.PdfDocument(path))
    testi = [_ocr_pagina_cache(path, i + 1, fonti) for i in range(npag)]
    rc = re.compile(_rx_tollerante(codice))
    con = [i for i, t in enumerate(testi) if rc.search(t)]
    if not con:
        raise ValueError("pdf_ocr: codice redazionale %s non letto in nessuna pagina" % codice)
    ult = max(con)
    a, m, gg = data_iso.split("-")
    rx = re.compile(r"DECRETO\s+%d\s*°?\s+%s\s+%s" % (int(gg), _MESI[int(m) - 1], _rx_tollerante(a)), re.I)
    prima = None
    for i in range(ult, -1, -1):
        if rx.search(testi[i]):
            prima = i
            break
    if prima is None:
        raise ValueError("pdf_ocr: intestazione «DECRETO %s» non letta" % data_iso)
    g = Grezzo()
    g.file_corrente = 4
    g.fid_corrente = g.apri_file(path)
    g.pagine_atto = (prima + 1, ult + 1)
    g.ocr = True
    g.fonti_ocr = {k: (fonti or {}).get(k) for k in ("cache_ocr", "tesseract", "tessdata")}
    g.zona("gu")
    edizione = edizione_registro or {}
    for n in range(prima + 1, ult + 2):
        righe = testi[n - 1].splitlines()
        if n == prima + 1:
            k = next(i for i, r in enumerate(righe) if rx.search(r))
            righe = righe[k:]
        if n == ult + 1:
            k = max(i for i, r in enumerate(righe) if rc.search(r))
            righe = righe[:k]
        inizio_pag = g.n
        for r in righe:
            g.confine()
            g.etichetta_qui(r)
            g.aggiungi(r + "\n", "OCR p.%d" % n)
            g.confine()
        tn = "".join(g.chars[inizio_pag : g.n])
        g.edizione.extend(bytearray(g.n - len(g.edizione)))
        for dich in edizione.get(n, []):
            dn = "".join(_norm_char(c) if c not in _INVISIBILI else "" for c in dich)
            if not dn:
                continue
            i = tn.find(dn)
            while i >= 0 and all(g.edizione[inizio_pag + i + d] for d in range(len(dn))):
                i = tn.find(dn, i + 1)
            if i < 0 and len(dn) >= 8:
                i, _r = _cerca(tn, dn, True)
                if i >= 0 and any(g.edizione[inizio_pag + i + d] for d in range(min(len(dn), len(tn) - i))):
                    i = -1
            if i >= 0:
                for d in range(min(len(dn), len(tn) - i)):
                    g.edizione[inizio_pag + i + d] = 1
    return g


def _parole_di(fl, pos_ok):
    out = []
    i = 0
    T = fl.testo()
    while i < fl.n:
        if pos_ok(i):
            j = i + 1
            while j < fl.n and pos_ok(j) and not fl.inizio_parola[j]:
                j += 1
            out.append((i, j, T[i:j]))
            i = j
        else:
            i += 1
    return out


def _tabelle_ocr(g, u, mb, b2a, perso, ed, simili=True):
    cella = [("#celle" in str(u.posizione(j))) for j in range(u.n)]
    pc = _parole_di(u, lambda j: cella[j] and not mb[j])
    if not pc:
        return {"parole_celle_libere": 0, "abbinate": 0, "abbinate_simili": 0, "caratteri": 0}
    pg = _parole_di(g, lambda i: perso[i] and not ed[i])
    from collections import defaultdict

    libere = defaultdict(list)
    for k, (j0, j1, t) in enumerate(pc):
        libere[t].append(k)
    usate = set()
    resto = []
    car = ab = 0

    def abbina(i0, i1, j0, j1):
        for d in range(i1 - i0):
            perso[i0 + d] = 0
        for d in range(j1 - j0):
            mb[j0 + d] = 1
            b2a[j0 + d] = i0 + min(d, i1 - i0 - 1)

    for i0, i1, t in pg:
        ks = libere.get(t)
        if ks:
            k = ks.pop(0)
            usate.add(k)
            abbina(i0, i1, pc[k][0], pc[k][1])
            car += i1 - i0
            ab += 1
        else:
            resto.append((i0, i1, t))
    sim = 0
    if not simili:
        resto = []
    rimaste = [k for k in range(len(pc)) if k not in usate]
    for i0, i1, t in resto:
        if len(t) < 4:
            continue
        best, bk = 0.0, None
        for k in rimaste:
            tk = pc[k][2]
            if abs(len(tk) - len(t)) <= 2:
                r = difflib.SequenceMatcher(None, t, tk, autojunk=False).ratio()
                if r > best:
                    best, bk = r, k
        if bk is not None and best >= 0.8:
            rimaste.remove(bk)
            abbina(i0, i1, pc[bk][0], pc[bk][1])
            car += i1 - i0
            sim += 1
    return {"parole_celle_libere": len(pc), "abbinate": ab, "abbinate_simili": sim, "caratteri": car}


def _ocr_dichiarate(g, perso, interno):
    pdf = (interno or {}).get("pdf") or {}
    dich = [
        ("discordi", [d.get("tesseract"), d.get("rapidocr")])
        for d in pdf.get("ocr_da_rivedere") or []
        if isinstance(d, dict)
    ]
    dich += [
        ("tolte_dopo_lacuna", [d.get("testo"), d.get("indipendente")])
        for d in pdf.get("tolte_dopo_lacuna") or []
        if isinstance(d, dict)
    ]
    A = g.testo()
    sp = bytearray(g.n)
    per = {}
    for tipo, letture in dich:
        for t in letture:
            n = _norm(t or "")
            if len(n) < 3:
                continue
            k = A.find(n)
            while k >= 0 and not any(perso[k : k + len(n)]):
                k = A.find(n, k + 1)
            if k < 0 and len(n) >= 8:
                k, _r = _cerca(A, n, True)
            if k >= 0:
                c = 0
                for x in range(k, min(g.n, k + len(n))):
                    if perso[x] and not sp[x]:
                        sp[x] = 1
                        c += 1
                per[tipo] = per.get(tipo, 0) + c
                break
    return {
        "righe_dichiarate": len(dich),
        "persi_nelle_righe_dichiarate": sum(sp),
        "per_tipo": per,
        "persi_non_dichiarati": sum(perso) - sum(sp),
    }


def _perdite_ocr(g, perso):
    if perso is None:
        return None
    out = []
    ed = getattr(g, "edizione", bytearray())
    for i0, i1 in _tratti(perso):
        L = sum(1 for x in range(i0, i1) if perso[x] and not (x < len(ed) and ed[x]))
        if not L:
            continue
        pos = str(g.posizione(i0))
        m = re.search(r"p\.(\d+)", pos)
        out.append(
            {
                "pagina": int(m.group(1)) if m else None,
                "posizione": pos,
                "lunghezza": L,
                "estratto": g.estratto(i0, i1, 300),
            }
        )
    return out


def _ocr_esito(g, U, occ, corpo, perso=None, interno=None):
    toll = getattr(g, "ocr_tollerati", [])
    nt = sum(x["lunghezza"] for x in toll)
    bl = []
    if corpo and nt > OCR_TOLL_QUOTA * corpo:
        bl.append(
            {
                "tipo": "pdf_ocr: discordanze tollerate oltre la quota",
                "caratteri": nt,
                "corpo": corpo,
                "quota": OCR_TOLL_QUOTA,
            }
        )
    in_piu = []
    j = 0
    while j < U.n:
        if not occ[j]:
            k = j
            while k < U.n and not occ[k]:
                k += 1
            if k - j > OCR_IN_PIU_MAX:
                t = "".join(U.chars[j:k])
                in_piu.append(
                    {
                        "nodo": str(U.posizione(j)),
                        "lunghezza": k - j,
                        "testo": t[:120],
                        "altrove_nella_lettura": t[:40] in g.testo(),
                    }
                )
            j = k
        else:
            j += 1
    for x in in_piu:
        bl.append(dict({"tipo": "pdf_ocr: uscita senza riscontro nella lettura OCR indipendente"}, **x))
    return {
        "pagine_atto": getattr(g, "pagine_atto", None),
        "tabelle": getattr(g, "ocr_tabelle", None),
        "tollerati_tratti": len(toll),
        "tollerati_caratteri": nt,
        "quota_tollerata": round(nt / corpo, 5) if corpo else None,
        "uscita_senza_riscontro": in_piu,
        "righe_escluse_dal_lettore": _ocr_dichiarate(g, perso, interno) if perso is not None else None,
        "tollerati_esempi": toll[:30],
        "perdite": _perdite_ocr(g, perso),
    }, bl


def cancello(json_pubblicato, interno, fonti, forma=True, modulo_forma=None):
    import importlib

    pub = json.load(open(json_pubblicato, encoding="utf-8")) if isinstance(json_pubblicato, str) else json_pubblicato
    if isinstance(interno, str):
        interno = json.load(open(interno, encoding="utf-8"))
    es = completezza_grezza(pub, interno, fonti, dettaglio=bool(forma))
    bloccanti = []
    if es["persi"]:
        bloccanti.append(
            {
                "tipo": "persi",
                "caratteri": es["persi"],
                "perdite": [
                    {k: p.get(k) for k in ("fonte", "zona", "posizione", "lunghezza", "estratto")}
                    for p in es["perdite"][:20]
                ],
            }
        )
    bloccanti += list(es.get("bloccanti_dettaglio") or [])
    out = {
        "atto": pub["id"],
        "ok": not bloccanti,
        "bloccanti": bloccanti,
        "persi": es["persi"],
        "avvisi": [],
        "completezza": es,
        "forma": None,
    }
    if forma:
        cf = modulo_forma
        if cf is None:
            try:
                from . import controlli_forma as cf
            except ImportError:
                import controlli_forma as cf
        elif isinstance(cf, str):
            cf = importlib.import_module(cf)
        f = cf.controlli_forma(pub, interno, fonti, sys.modules[__name__], esito_completezza=es)
        out["forma"] = f
        out["avvisi"] = (
            [dict(x, controllo="F3_dichiarati") for x in f.get("F3_dichiarati") or [] if x.get("esito") != "verificata"]
            + [
                dict(x, controllo="voci_separate")
                for x in f.get("voci_separate") or []
                if x.get("esito") != "verificata"
            ]
            + [
                dict(x, controllo="difetti_fonte_corretti")
                for x in f.get("difetti_fonte_corretti") or []
                if x.get("esito") != "verificata"
            ]
            + [
                dict(x, controllo="forma_della_fonte")
                for x in f.get("forma_della_fonte") or []
                if x.get("esito") != "verificata"
            ]
        )
        out["forma_conteggi"] = {k: len(f.get(k) or []) for k in ("F1", "F2", "F3", "F4", "F3_allegati")}
        out["forma_conteggi"]["F1_non_spiegati"] = f.get("F1_non_spiegati")
    return out


def _tf_senza_campo(pub, interno, ignorati, tf_voce):
    nodi = {}

    def w(n):
        nodi[n.get("id")] = n
        for f in n.get("figli") or []:
            w(f)

    for x in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
        w(x)

    def unione(n, etichette):
        parti = []

        def v(m, radice):
            if not radice:
                if etichette and m.get("etichetta"):
                    parti.append(str(m["etichetta"]))
                for c in ("rubrica", "testo", "didascalia"):
                    if m.get(c):
                        parti.append(str(m[c]))
                for riga in m.get("celle") or []:
                    for c in riga:
                        if isinstance(c, str):
                            parti.append(c)
            for f in m.get("figli") or []:
                v(f, False)

        v(n, True)
        return _norm(" ".join(parti))

    tf = (interno or {}).get("testo_fonte") or {}
    out = {"verificati": 0, "uguali": 0, "diversi": []}
    for x in ignorati:
        nid, campo = x.get("id"), x.get("campo")
        o = (tf_voce or {}).get(nid, {}) if x.get("origine") == "registri della voce" else tf.get(nid, {})
        t = o.get(campo)
        if not isinstance(t, str):
            continue
        out["verificati"] += 1
        a = _norm(t)
        n = nodi.get(nid)
        if n is None:
            out["diversi"].append(
                {"id": nid, "campo": campo, "origine": x.get("origine"), "differenza": "nodo assente"}
            )
            continue
        b0, b1 = unione(n, False), unione(n, True)
        if a in (b0, b1):
            out["uguali"] += 1
            continue
        b = (
            b1
            if difflib.SequenceMatcher(None, a, b1, autojunk=False).ratio()
            >= difflib.SequenceMatcher(None, a, b0, autojunk=False).ratio()
            else b0
        )
        sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
        diff = []
        for op, i0, i1, j0, j1 in sm.get_opcodes():
            if op != "equal":
                diff.append({"testo_fonte": a[i0:i1][:120], "discendenti": b[j0:j1][:120]})
        out["diversi"].append(
            {
                "id": nid,
                "campo": campo,
                "origine": x.get("origine"),
                "caratteri_testo_fonte": len(a),
                "caratteri_discendenti": len(b),
                "differenza": diff[:10],
            }
        )
    return out


def completezza_grezza(json_pubblicato, interno, fonti, dettaglio=False):
    from collections import Counter, defaultdict

    pub = json.load(open(json_pubblicato, encoding="utf-8")) if isinstance(json_pubblicato, str) else json_pubblicato
    if isinstance(interno, str):
        interno = json.load(open(interno, encoding="utf-8"))
    interno = dict(interno.get("_interno", interno)) if interno else {}
    interno["_perimetro"] = pub.get("perimetro") or {}
    tdi_dich = list(interno.get("tabelle_da_immagine") or [])
    for it, a in enumerate(tdi_dich):
        for k in ("dove", "file", "sha256", "fileref", "ricostruzione"):
            if k not in a:
                raise KeyError("tabelle_da_immagine[%d]: manca la chiave %s" % (it, k))
    tdi_base = len(interno.get("aree_pdf") or []) + len(interno.get("tabelle_formex") or [])
    if tdi_dich:
        interno["tabelle_formex"] = list(interno.get("tabelle_formex") or []) + [
            dict(a, tbl="IMG:%s" % a["fileref"]) for a in tdi_dich
        ]
    spente = set(fonti.get("regole_spente") or [])
    opz = {
        "A": "A" not in spente,
        "B1": "B1" not in spente,
        "B2": "B2" not in spente,
        "U": "U" not in spente,
        "TF": "TF" not in spente,
        "P": "P" not in spente,
        "R3B": "R3B" not in spente,
        "PS": "PS" not in spente,
        "PG": "PG" not in spente,
        "RS": "RS" not in spente,
        "ET": "ET" not in spente,
        "CW": "CW" not in spente,
        "PF": "PF" not in spente,
        "AL": "AL" not in spente,
        "FF": "FF" not in spente,
        "TFP": "TFP" not in spente,
        "SM": "SM" not in spente,
        "VF": "VF" not in spente,
        "VZ": "VZ" not in spente,
        "VP": "VP" not in spente,
        "VA": "VA" not in spente,
        "VB": "VB" in fonti.get("regole_accese", ()),
        "LA": "LA" not in spente,
        "VG": "VG" not in spente,
        "L1": "L1" not in spente,
        "L2": "L2" not in spente,
        "L3": "L3" not in spente,
        "M1": "M1" not in spente,
        "M2": "M2" not in spente,
        "N1": "N1" not in spente,
        "N3": "N3" not in spente,
    }
    _OPZ_REG["CW"] = opz["CW"]
    _OPZ_REG["AL"] = opz["AL"]
    _OPZ_REG["N1"] = opz["N1"]
    _OPZ_REG["N3"] = opz["N3"]
    _OPZ_REG["VF"] = opz["VF"]
    _OPZ_REG["VZ"] = opz["VZ"]
    _OPZ_REG["VP"] = opz["VP"]
    _OPZ_REG["VA"] = opz["VA"]
    _OPZ_REG["VB"] = opz["VB"]
    _OPZ_REG["VG"] = opz["VG"]
    unita_sca_tutte = []
    regs_sca = []
    atto = pub["id"]
    anomalie = []
    togli = (
        ([] if opz["R3B"] else ["aree_pdf", "tabelle_formex"])
        + ([] if opz["PG"] else ["pagine_geometriche"])
        + ([] if opz["FF"] else ["formule_formex"])
    )
    g0, path0 = carica_grezzo(pub, {k: v for k, v in interno.items() if k not in togli}, fonti)
    anomalie.extend(getattr(g0, "anomalie_geom", []))
    voci_af = (interno.get("altre_fonti") or []) if opz["A"] else []
    if voci_af and pub["sorgente"].get("scelta") != "akn":
        raise ValueError("altre_fonti dichiarate per un atto non letto da AKN")
    if voci_af:
        gruppi, p_tutto, p_rubrica, ids = _prepara_altre_fonti(pub, voci_af, fonti, anomalie)
    else:
        gruppi, p_tutto, p_rubrica = [], {}, {}
        ids = None
    di, pos_nodo = _possessori(pub, p_tutto, p_rubrica)
    tutte_sca = list(interno.get("scartato") or []) + [x for gr in gruppi for x in gr["registri"]["scartato"]]
    fuori_elenco = []
    if opz["B2"] and tutte_sca:
        motivi = set(fonti["motivi_scarto"])

        def filtra(lista, origine):
            ok = []
            for x in lista:
                m = x.get("motivo") if isinstance(x, dict) else None
                if m in motivi:
                    ok.append(x)
                else:
                    t = x["testo"] if isinstance(x, dict) else str(x)
                    fuori_elenco.append(
                        {
                            "origine": origine,
                            "dove": x.get("dove") if isinstance(x, dict) else None,
                            "motivo": m,
                            "testo": t,
                            "norm": _norm(t),
                        }
                    )
            return ok
    else:

        def filtra(lista, origine):
            return list(lista)

    sca_glob = filtra(interno.get("scartato") or [], "_interno")
    u_app_glob = unita_registro(interno.get("apparato") or {}, "_interno", "apparato")
    u_sca_glob = unita_registro(sca_glob, "_interno", "scartato")
    spo_tutte = [(x, "_interno", None) for x in (interno.get("spostato") or [])]
    for gi, gr in enumerate(gruppi):
        spo_tutte += [(x, "altre_fonti[%d]" % gr["voci"][0], gi) for x in gr["registri"]["spostato"]]
    spo_per_fonte = defaultdict(list)
    spo_senza_fonte = []
    for x, orig, fonte_reg in spo_tutte:
        dv = x.get("dove") if isinstance(x, dict) else None
        d0, _pg = _dove_pagina(dv)
        if opz["B1"]:
            if not d0 or "/" not in str(d0) or not str(d0).startswith(atto + "/"):
                spo_senza_fonte.append(
                    {
                        "dove": dv,
                        "testo": x["testo"],
                        "origine": orig,
                        "perche": "dove senza partizione: la voce non copre niente",
                    }
                )
                continue
            if d0 not in pos_nodo:
                spo_senza_fonte.append(
                    {"dove": dv, "testo": x["testo"], "origine": orig, "perche": "dove inesistente nell'uscita"}
                )
                continue
        spo_per_fonte[fonte_reg].append(x)
    tab_glob = interno.get("tabelle_caratteri") or {}
    tab_fatte = set()
    tab_rec = {}

    def tab_restanti():
        return {k: [t for i, t in enumerate(v) if (k, i) not in tab_fatte] for k, v in tab_glob.items()}, {
            k: [i for i, t in enumerate(v) if (k, i) not in tab_fatte] for k, v in tab_glob.items()
        }

    def nodi_di(fonte):
        return {nid for nid, f in pos_nodo.items() if f == fonte}

    corr_voci = _correzioni_statiche(pub, interno, fonti)
    opz["_correzioni"] = [
        {"n": v["n"], "norm_akn": v["_norm_akn"], "tolti": v["_tolti"], "statica_ok": not v["problemi"]}
        for v in corr_voci
    ]
    nodi_piu_tutti = Counter()
    risultati = []
    tutte_perdite = []
    aree_tot = []
    spo_diag = {"senza_uscita": [], "assenti": [], "non_usate": []}
    elenco = [(None, g0, path0)]
    for gi, gr in enumerate(gruppi):
        p = _file_altra_fonte(fonti, gr["file"], gr["sha256"])
        elenco.append(
            (
                gi,
                grezzo_altra_fonte(
                    p,
                    gr["nel_file"],
                    gr["parte"],
                    gr.get("da"),
                    gr["dove"][0] if gr["dove"] else None,
                    anomalie,
                    gr["voci"][0],
                    interno.get("profilo_ricerca"),
                ),
                p,
            )
        )
    tf_unito = {}
    for gi, gr in enumerate(gruppi):
        for idn, campi in gr["registri"]["testo_fonte"].items():
            for c, t in campi.items():
                if di(idn, c) == gi:
                    tf_unito.setdefault(idn, {})[c] = t
    U = costruisci_uscita(
        pub,
        interno,
        None,
        prende=None,
        titolo=True,
        tf_voce=tf_unito,
        solo_pieni=opz["TF"],
        sintetizza=not opz["L1"],
        usa_tf=not opz["TFP"],
    )
    BU = U.parole()[1]
    occ = bytearray(U.n)
    indice_U = _indice_uscita(U)
    princ = None
    in_corso = []
    diag_fonti = []
    for fonte, g, path in elenco:
        if fonte is None:
            tfv = None
            unita_app = u_app_glob
            unita_sca = u_sca_glob
            nome = os.path.basename(path)
        else:
            gr = gruppi[fonte]
            tfv = gr["registri"]["testo_fonte"]
            unita_app = (
                sum((unita_registro(a, "altre_fonti", "apparato") for a in gr["registri"]["apparato"]), []) + u_app_glob
            )
            unita_sca = (
                unita_registro(
                    filtra(gr["registri"]["scartato"], "altre_fonti[%d]" % gr["voci"][0]), "altre_fonti", "scartato"
                )
                + u_sca_glob
            )
            nome = "%s#%s" % (gr["file"], list(gr["nel_file"].values())[0])
        punto = (
            _fai_punto(
                g,
                atto,
                interno.get("provenienza") or {},
                gruppi[fonte]["dove"] if fonte is not None else None,
                opz["PF"],
            )
            if opz["P"]
            else None
        )
        reg_app = Registro(unita_app, opz["U"], punto, g.testo(), g)
        reg_sca = Registro(unita_sca, opz["U"], punto, g.testo(), g)
        unita_sca_tutte.extend(unita_sca)
        regs_sca.append(reg_sca)
        tdich, tidx = tab_restanti()
        ammessi = nodi_di(fonte)

        def fai_uscita(escludi, fonte=fonte, tfv=tfv):
            return costruisci_uscita(
                pub,
                interno,
                escludi,
                prende=lambda nid, c: di(nid, c) == fonte,
                sintetizza=not opz["L1"],
                titolo=(fonte is None),
                tf_voce=tfv,
                solo_pieni=opz["TF"],
                usa_tf=not opz["TFP"],
            )

        gen = _confronta_fonte(
            g, path, pub, interno, fai_uscita, tdich, ammessi, reg_app, reg_sca, spo_per_fonte.get(fonte, []), opz, nome
        )
        u_f, b2a_f = next(gen)
        mappa = _mappa_uscita(u_f, U, indice_U)
        for j in range(u_f.n):
            if b2a_f[j] >= 0:
                occ[mappa[j]] = 1
        in_corso.append((fonte, gen, u_f, b2a_f, mappa))
    for fonte, gen, u_f, b2a_f, mappa in in_corso:
        r, dg = gen.send({"U": U, "BU": BU, "occ": occ, "mappa": mappa})
        for j in range(u_f.n):
            if b2a_f[j] >= 0:
                occ[mappa[j]] = 1
        r["_u"], r["_mappa"] = u_f, mappa
        for rec in dg["tabelle"]:
            ik = tidx[rec["allegato"]][rec["indice"]]
            rec["indice"] = ik
            if rec.get("esito", "").startswith("multinsieme"):
                tab_fatte.add((rec["allegato"], ik))
                tab_rec[(rec["allegato"], ik)] = rec
            elif fonte is None:
                tab_rec.setdefault((rec["allegato"], ik), rec)
        r["voci"] = gruppi[fonte]["voci"] if fonte is not None else None
        r["motivi"] = gruppi[fonte]["motivi"] if fonte is not None else None
        r["dove"] = gruppi[fonte]["dove"] if fonte is not None else None
        r["parte"] = gruppi[fonte]["parte"] if fonte is not None else None
        risultati.append(r)
        tutte_perdite.extend(dg["perdite"])
        aree_tot.extend(dg.get("aree_pdf") or [])
        spo_diag["senza_uscita"] += dg["spo_senza_uscita"]
        spo_diag["assenti"] += dg["spo_assenti"]
        spo_diag["non_usate"] += dg["spo_non_usate"]
        if fonte is None:
            princ = dg
        dg["fonte"] = nome
        dg["mappa"] = mappa
        diag_fonti.append(dg)
    for r in risultati:
        u_f, mappa = r.pop("_u"), r.pop("_mappa")
        nodi = Counter()
        n_piu = 0
        for j in range(u_f.n):
            if not occ[mappa[j]]:
                n_piu += 1
                nodi[str(u_f.posizione(j)).split("#")[0]] += 1
        nodi_piu_tutti.update(nodi)
        r["uscita_in_piu"] = n_piu
        r["uscita_in_piu_nodi"] = dict(nodi.most_common(20))
    B0 = BU
    rip = defaultdict(set)
    sost = []
    for gr in gruppi:
        nf = gr["nel_file"]
        if "eId" in nf:
            sost.append(("eId", nf["eId"]))
        elif "nome" in nf:
            sost.append(("nome", nf["nome"]))
        elif "elemento" in nf:
            sost.append(("elemento", nf["elemento"]))
    fe_norm = [(x["norm"], x["motivo"]) for x in fuori_elenco if x["norm"]]
    spo_altrove = sorted(
        {_norm(x["testo"]) for x in spo_diag["non_usate"]} | {_norm(x["testo"]) for x in spo_senza_fonte},
        key=len,
        reverse=True,
    )
    spo_altrove = [t for t in spo_altrove if len(t) >= 4]
    for p in tutte_perdite:
        frag = p["norm"]
        if p["lunghezza"] >= 15 and B0.find(frag) >= 0:
            p["nota"] = "presente altrove nell'uscita (fuori sequenza)"
        m = re.search(r"p\.(\d+)$", str(p["posizione"]))
        if m:
            rip[frag].add(m.group(1))
        if p["fonte"] == risultati[0]["fonte"] and sost:
            ps = str(p["posizione"])
            for forma, val in sost:
                if (
                    (
                        forma == "eId"
                        and (
                            ps == val
                            or ps.startswith(val + "__")
                            or ps.endswith("> " + val)
                            or (" > " + val + "__") in ps
                        )
                    )
                    or (forma == "nome" and p["zona"] == "all:" + val)
                    or (forma == "elemento" and p["zona"] == val)
                ):
                    p["sostituito"] = "%s=%s" % (forma, val)
                    p["nota"] = (
                        (p.get("nota") + "; ") if p.get("nota") else ""
                    ) + "nel grezzo principale, dentro un punto che altre_fonti prende da un altro file (%s=%s)" % (
                        forma,
                        val,
                    )
                    break
        if p["fonte"] == risultati[0]["fonte"] and spo_altrove:
            hit = next((t for t in spo_altrove if t in frag), None)
            if hit:
                p["spostato_altrove"] = hit
                p["nota"] = (
                    (p.get("nota") + "; ") if p.get("nota") else ""
                ) + "contiene il testo di una voce di spostato senza riscontro"
        if fe_norm and p["lunghezza"] >= 1:
            mm = [mo for t, mo in fe_norm if frag in t or (len(t) >= 4 and t in frag)]
            if mm:
                p["fuori_elenco"] = mm[0]
                p["nota"] = (
                    (p.get("nota") + "; ") if p.get("nota") else ""
                ) + "testo di una voce di scartato con motivo fuori elenco (%s)" % str(mm[0])[:60]
    altre = {}
    for k, v in interno.items():
        if k in ("apparato", "scartato", "testo_fonte", "testo_sorgente", "provenienza", "_perimetro", "altre_fonti"):
            continue
        tt = "".join(_norm_char(c) for c in " ".join(_testi(v)))
        if tt:
            altre[k] = tt
    for p in tutte_perdite:
        if p["lunghezza"] >= 8:
            chiavi = [k for k, tt in altre.items() if p["norm"] in tt]
            if chiavi:
                p["nota"] = (
                    ((p.get("nota") + "; ") if p.get("nota") else "")
                    + "testo presente in _interno."
                    + ",".join(chiavi)
                    + " (chiave non prevista dal contratto)"
                )
    for p in tutte_perdite:
        if len(rip.get(p["norm"], ())) >= 3:
            p["nota"] = ((p.get("nota") + "; ") if p.get("nota") else "") + "ripetuta uguale su %d pagine" % len(
                rip[p["norm"]]
            )
    somma = lambda k: sum(r[k] for r in risultati)
    per_motivo = Counter()
    for r in risultati:
        per_motivo.update(r["scartato_per_motivo"])
    file_altri = sorted({gruppi[i]["file"] for i in range(len(gruppi))})
    fe_mot = Counter(str(x["motivo"]) for x in fuori_elenco)
    file_atto = {}
    for _f, gg, _p in elenco:
        for nome_f, sha_f in getattr(gg, "fonti_file", []):
            file_atto.setdefault(nome_f, set()).add(sha_f)
    anomalie_file = []
    viste_f = set()
    for un in unita_sca_tutte:
        v = un.voce
        if not isinstance(v, dict) or not v.get("file") or id(v) in viste_f:
            continue
        viste_f.add(id(v))
        nome_v = os.path.basename(str(v["file"]))
        if nome_v not in file_atto:
            perche = "file non fra le fonti dell'atto"
        elif v.get("sha256") not in file_atto[nome_v]:
            perche = "sha256 del file diverso"
        else:
            continue
        anomalie_file.append(
            {
                "tipo": "scartato: " + perche,
                "origine": un.origine,
                "dove": v.get("dove"),
                "motivo": v.get("motivo"),
                "file": v.get("file"),
                "sha256": v.get("sha256"),
                "testo": str(v.get("testo"))[:200],
            }
        )
    anomalie_app = []
    if opz["N1"]:
        ids_n = set()

        def w_ids(n):
            ids_n.add(n.get("id"))
            for f in n.get("figli") or []:
                w_ids(f)

        for x in (pub.get("partizioni") or []) + (pub.get("allegati") or []):
            w_ids(x)
        regs_app = [("_interno", interno.get("apparato") or {})] + [
            ("altre_fonti[%d]" % gr["voci"][0], a) for gr in gruppi for a in gr["registri"]["apparato"]
        ]
        for org, ap in regs_app:
            if not isinstance(ap, dict):
                anomalie_app.append({"tipo": "apparato: registro non in forma {id: note}", "origine": org})
                continue
            for k, v in ap.items():
                if k not in ids_n and not re.match(r"^%s/attachment «.+»$" % re.escape(atto), str(k)):
                    anomalie_app.append(
                        {
                            "tipo": "apparato: chiave senza nodo",
                            "origine": org,
                            "dove": k,
                            "testo": " ".join(_testi(v))[:200],
                        }
                    )
    senza_riscontro = (
        anomalie_file
        + anomalie_app
        + [dict(x, tipo="spostato: %s" % x["perche"]) for x in spo_senza_fonte]
        + [
            dict(
                x,
                tipo="spostato: testo non trovato dentro il nodo del dove"
                if opz["B1"]
                else "spostato: testo senza punto libero nell'uscita",
            )
            for x in spo_diag["senza_uscita"]
        ]
        + [dict(x, tipo="spostato: nessun tratto del grezzo uguale al testo") for x in spo_diag["non_usate"]]
        + [
            {
                "tipo": "scartato: motivo fuori elenco",
                "origine": x["origine"],
                "dove": x["dove"],
                "motivo": x["motivo"],
                "testo": x["testo"][:200],
            }
            for x in fuori_elenco
        ]
        + [dict(a) for a in anomalie]
        + [dict(x, tipo="testo_fonte senza campo pubblicato") for x in U.tf_ignorati]
        + [dict(x, tipo="scartato senza motivo") for r in risultati for x in (r.get("scartato_senza_motivo") or [])]
        + [dict(x, tipo="area_pdf: " + x["anomalia"]) for x in aree_tot if x.get("anomalia")]
    )
    es = Esito(
        atto=atto,
        grezzo=path0,
        scelta=pub["sorgente"].get("scelta"),
        corpo=somma("corpo"),
        uscita=somma("uscita"),
        apparato=somma("apparato"),
        scartato=somma("scartato"),
        spostato=somma("spostato"),
        persi=somma("persi"),
        corpo_principale=risultati[0]["corpo"],
        corpo_altre_fonti=sum(r["corpo"] for r in risultati[1:]),
        altre_fonti_file=len(file_altri),
        altre_fonti_elenco_file=file_altri,
        altre_fonti_voci=len(voci_af),
        altre_fonti_confronti=len(gruppi),
        scartato_per_motivo=dict(per_motivo),
        scartato_fuori_elenco=len(fuori_elenco),
        scartato_motivi_fuori_elenco=dict(fe_mot),
        voci_senza_riscontro=senza_riscontro,
        spostato_voci=len(spo_tutte),
        spostato_senza_uscita=spo_diag["senza_uscita"],
        spostato_assenti_uscita=spo_diag["assenti"],
        spostato_non_usate=spo_diag["non_usate"],
        spostato_senza_fonte=spo_senza_fonte,
        spostato_sciolti=somma("spostato_sciolti"),
        tabelle_caratteri=[tab_rec[k] for k in sorted(tab_rec)],
        edizione_esclusa=risultati[0]["edizione_esclusa"],
        fuori_perimetro=risultati[0]["fuori_perimetro"],
        uscita_in_piu=somma("uscita_in_piu"),
        uscita_tot=somma("uscita_tot"),
        troppo_grandi=somma("troppo_grandi"),
        isolati_tolti=somma("isolati_tolti"),
        fonti=[{k: v for k, v in r.items()} for r in risultati],
        perdite=[{k: v for k, v in p.items() if k != "norm"} for p in tutte_perdite],
        scartato_presente="scartato" in interno,
        regole_spente=sorted(spente),
        aree_pdf=[x for x in aree_tot if not x.get("anomalia") or "caratteri_grezzo" in x],
    )
    es["testo_fonte_differenze"] = _tf_differenze(pub, interno, gruppi) if opz["TFP"] else []
    libere, parziali, viste = [], 0, {}
    if opz["U"]:
        for un in unita_sca_tutte:
            if un.voce is not None:
                viste.setdefault(id(un.voce), (un.voce, un.origine, set()))[2].add(un)
        for _k, (v, org, uu) in viste.items():
            usate = sum(1 for x in uu if x.usata)
            if usate == 0:
                libere.append(
                    {
                        "origine": org,
                        "dove": v.get("dove"),
                        "motivo": v.get("motivo"),
                        "testo": str(v.get("testo"))[:300],
                        "righe": len(uu),
                    }
                )
            elif usate < len(uu):
                parziali += 1
    in_piu_punto = []
    if opz["U"] and opz["LA"]:
        membri = [set(x for l in reg.per_riga.values() for x in l) for reg in regs_sca]
        a2b_f = [None] * len(regs_sca)
        for _k, (v, org, uu) in viste.items():
            if any(x.usata for x in uu):
                continue
            trovata = None
            for fi_k, (reg, dg, mem, rk) in enumerate(zip(regs_sca, diag_fonti, membri, risultati)):
                g = reg.g
                A = g.testo()
                ma = dg["ma"]
                for un in uu:
                    if un not in mem:
                        continue
                    p = reg._punto(un) if reg.punto else None
                    if not isinstance(p, tuple):
                        continue
                    L = len(un.riga)
                    k = A.find(un.riga, p[0], p[1] + 1)
                    while k >= 0:
                        corta_ok = (
                            L >= 30
                            or not _OPZ_REG.get("CW", True)
                            or (g.inizio_parola[k] and (k + L >= g.n or g.inizio_parola[k + L]))
                        )
                        stesso = False
                        if corta_ok and reg.ammessa(un, k) and all(ma[k : k + L]):
                            if a2b_f[fi_k] is None:
                                a2b_f[fi_k] = {x: j for j, x in enumerate(dg["b2a"]) if x >= 0}
                            d0 = str(_dove_pagina(un.dove)[0] or "")
                            jj = [a2b_f[fi_k].get(x) for x in range(k, k + L)]
                            stesso = all(
                                j is not None and _id_dentro(str(dg["u"].posizione(j)).split("#")[0], d0) for j in jj
                            )
                        if stesso:
                            trovata = {
                                "fonte": rk["fonte"],
                                "posizione": g.posizione(k),
                                "estratto": g.estratto(max(0, k - 20), min(g.n, k + L + 20)),
                            }
                            break
                        k = A.find(un.riga, k + 1, p[1] + 1)
                    if trovata:
                        break
                if trovata:
                    break
            if trovata:
                in_piu_punto.append(
                    dict(
                        {
                            "tipo": "scartato: voce in piu' nel suo punto (testo gia' allineato all'uscita)",
                            "origine": org,
                            "dove": v.get("dove"),
                            "motivo": v.get("motivo"),
                            "testo": str(v.get("testo"))[:200],
                        },
                        **trovata,
                    )
                )
    es["voci_senza_riscontro"] = list(es["voci_senza_riscontro"]) + in_piu_punto
    es["scartato_voci_in_piu_nel_punto"] = len(in_piu_punto)
    es["voci_senza_riscontro_per_tipo"] = dict(
        Counter(str(x.get("tipo") or x.get("anomalia") or "?") for x in es["voci_senza_riscontro"])
    )
    es["scartato_voci_libere"] = libere
    es["scartato_voci_in_parte_libere"] = parziali
    es["scartato_voci"] = len(viste)
    es["bloccanti"] = len(fuori_elenco)
    es["bloccanti_dettaglio"] = [
        {
            "tipo": "scartato: motivo fuori elenco",
            "origine": x["origine"],
            "dove": x["dove"],
            "motivo": x["motivo"],
            "testo": x["testo"][:200],
        }
        for x in fuori_elenco
    ]
    tdi_voci, tdi_bl = _tdi_esito(tdi_dich, tdi_base, aree_tot, getattr(princ["g"], "img_lette", {}), fonti, pub)
    es["tabelle_da_immagine"] = tdi_voci
    es["bloccanti"] += len(tdi_bl)
    es["bloccanti_dettaglio"] += tdi_bl
    lr_voci, lr_bl = _lacune_esito(pub, interno, fonti)
    es["lacune_recuperate"] = lr_voci
    cd_voci, cd_bl = _celle_decise_esito(pub, interno, fonti)
    es["celle_decise"] = cd_voci
    for v in es["tabelle_da_immagine"]:
        dd = (v.get("confronto") or {}).get("differenza_uscita_meno_grezzo")
        if isinstance(dd, dict):
            spieg = Counter()
            for c in cd_voci:
                if c.get("esito") == "verificata" and c.get("tabella") in (v.get("dove") or []):
                    spieg += Counter(_norm(c["tu"])) - Counter(_norm(c["formex"]))
            v["differenza_uscita_spiegata_da_celle_decise"] = not (Counter(dd) - spieg)
    es["bloccanti"] += len(lr_bl) + len(cd_bl)
    es["bloccanti_dettaglio"] += lr_bl + cd_bl
    gz_voci, gz_bl = _correzioni_esito(corr_voci, risultati, nodi_piu_tutti)
    es["correzioni_dalla_gazzetta"] = gz_voci
    es["corretto_dalla_gazzetta"] = somma("corretto_dalla_gazzetta")
    es["bloccanti"] += len(gz_bl)
    es["bloccanti_dettaglio"] += gz_bl
    if getattr(g0, "ocr", False):
        es["ocr"], ocr_bl = _ocr_esito(g0, U, occ, es["corpo"], princ.get("perso"), interno)
        es["bloccanti"] += len(ocr_bl)
        es["bloccanti_dettaglio"] += ocr_bl
    es["ok"] = es["persi"] == 0 and es["bloccanti"] == 0
    es["testo_fonte_senza_campo"] = _tf_senza_campo(pub, interno, U.tf_ignorati, tf_unito)
    es["perdite_per_zona"] = {}
    for p in tutte_perdite:
        zz = p["zona"].split(":")[0] if p["zona"] else "?"
        es["perdite_per_zona"][zz] = es["perdite_per_zona"].get(zz, 0) + p["lunghezza"]
    if dettaglio:
        es._g, es._u, es._b2a, es._ma = princ["g"], princ["u"], princ["b2a"], princ["ma"]
        es._fonti, es._U, es._occ = diag_fonti, U, occ
    return es
