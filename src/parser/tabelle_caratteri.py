"""Rebuilds tables drawn with characters in annex text."""

from __future__ import annotations

import re
from collections import Counter

from parser.config import carica, pdf_assente


def _cfg() -> dict:
    return carica()["tabelle_caratteri"]


def _spazi(r: str) -> str:
    return re.sub(r"[ \t ]+", " ", r).strip()


class NonTabella(ValueError):
    pass


def _separatore(r: str) -> bool:
    return re.fullmatch(_cfg()["separatore"], r.strip()) is not None


def _unisci(pezzi: list[str]) -> tuple[str, list[str]]:
    out, riunite = "", []
    for p in (x.strip() for x in pezzi):
        if not p:
            continue
        if out and (
            (re.search(r"[a-zà-ÿ]-$", out) and re.match(r"[a-zà-ÿ]", p))
            or (re.search(r"[A-ZÀ-Þ]-$", out) and re.match(r"[A-ZÀ-Þ]", p))
        ):
            riunite.append(out.split(" ")[-1][:-1] + p.split(" ")[0])
            out = out[:-1] + p
        else:
            out = (out + " " + p) if out else p
    return _spazi(out), riunite


def _griglia(righe: list[str]) -> tuple[list[list[str]], list[str], int]:
    ind = Counter(len(r) - len(r.lstrip()) for r in righe if not _separatore(r)).most_common(1)[0][0]
    buoni = {r.strip() for r in righe if _separatore(r) and len(r) - len(r.lstrip()) == ind}
    riallineate = sum(1 for r in righe if _separatore(r) and len(r) - len(r.lstrip()) != ind and r.strip() in buoni)
    righe = [(" " * ind + r.strip()) if _separatore(r) and r.strip() in buoni else r for r in righe]
    con = [r for r in righe if _separatore(r) and r.lstrip().startswith("+")]
    for k, r in enumerate(righe):
        if _separatore(r) and "+" not in r:
            uguale = next(
                (
                    x
                    for x in con
                    if len(x.rstrip()) == len(r.rstrip()) and len(x) - len(x.lstrip()) == len(r) - len(r.lstrip())
                ),
                None,
            )
            if uguale is not None:
                righe[k] = "".join("+" if c == "+" else r[i] for i, c in enumerate(uguale.rstrip()))
                riallineate += 1
    rientro = min(len(r) - len(r.lstrip()) for r in righe)
    rr = [r[rientro:].rstrip() for r in righe]
    w = max(len(r) for r in rr)
    g = [r.ljust(w) for r in rr]
    h = len(g)
    if g[0][0] != "+" or g[-1][0] != "+" or g[0].rstrip()[-1] != "+":
        raise NonTabella("griglia senza angolo «+» in alto a sinistra, in basso a sinistra o in alto a destra")

    def bordo_sotto(top, left, bottom, right):
        if g[bottom][left] != "+":
            return False
        if any(g[bottom][x] not in "-=+" for x in range(left + 1, right)):
            return False
        return all(g[y][left] in "|+" for y in range(top + 1, bottom))

    def giu(top, left, right):
        for y in range(top + 1, h):
            c = g[y][right]
            if c == "+":
                if bordo_sotto(top, left, y, right):
                    return y
            elif c != "|":
                return None
        return None

    def cella(top, left):
        for x in range(left + 1, w):
            c = g[top][x]
            if c == "+":
                y = giu(top, left, x)
                if y is not None:
                    return y, x
            elif c not in "-=":
                return None
        return None

    fatte, celle, angoli, divise = set(), [], [(0, 0)], 0
    coperto = [[False] * w for _ in range(h)]
    bordo = [[False] * w for _ in range(h)]
    while angoli:
        top, left = angoli.pop(0)
        if (top, left) in fatte or top >= h - 1 or left >= w - 1 or g[top][left] != "+":
            continue
        r = cella(top, left)
        if r is None:
            continue
        fatte.add((top, left))
        bottom, right = r
        dentro = range(top + 1, bottom)
        tagli = [
            x
            for x in range(left + 1, right)
            if any(g[y][x] == "|" for y in dentro) and all(g[y][x] in "| " for y in dentro)
        ]
        divise += len(tagli)
        bordi_x = [left] + tagli + [right]
        for a, b in zip(bordi_x, bordi_x[1:]):
            celle.append((top, a, bottom, b))
        for x in range(left, right + 1):
            bordo[top][x] = bordo[bottom][x] = True
        for y in range(top, bottom + 1):
            for x in bordi_x:
                bordo[y][x] = True
        for y in dentro:
            for x in range(left + 1, right):
                if x not in tagli:
                    coperto[y][x] = True
        angoli += [(top, right), (bottom, left)]
    for y in range(h):
        for x in range(w):
            if not coperto[y][x] and not bordo[y][x] and g[y][x] != " ":
                raise NonTabella("testo fuori dalle celle della griglia (riga %d: «%s»)" % (y + 1, rr[y].strip()[:60]))
    ys = sorted({c[0] for c in celle} | {c[2] for c in celle})
    xs = sorted({c[1] for c in celle} | {c[3] for c in celle})
    tab = [[""] * (len(xs) - 1) for _ in range(len(ys) - 1)]
    riunite = []
    for top, left, bottom, right in celle:
        t, k = _unisci([g[y][left + 1 : right] for y in range(top + 1, bottom)])
        riunite += k
        tab[ys.index(top)][xs.index(left)] = t
    return [r for r in tab if any(r)], riunite, riallineate + divise


def _barre(righe: list[str]) -> tuple[list[list[str]], list[str], int]:
    contenuto = [r for r in righe if not _separatore(r)]
    pos = Counter(i for r in contenuto for i, ch in enumerate(r) if ch == "|")
    confini = sorted(i for i, q in pos.items() if q * 2 >= len(contenuto))
    for r in contenuto:
        for i in confini:
            if i < len(r) and r[i] != "|" and (r[i] != " " or r[i + 1 :].strip()):
                raise NonTabella("testo sulla linea di una colonna (riga «%s»)" % _spazi(r)[:60])
        if [i for i, ch in enumerate(r) if ch == "|" and i not in confini]:
            raise NonTabella("barra fuori dalle colonne (riga «%s»)" % _spazi(r)[:60])
    tagli = [-1] + confini + [max(len(r) for r in righe) + 1]
    n = len(tagli) - 1

    def coperte(sep):
        inizio = len(sep) - len(sep.lstrip(" "))
        return {k for k in range(n) if tagli[k + 1] > inizio}

    fasce, chiude, corrente, sopra = [], [], [], set(range(n))
    for r in righe:
        if _separatore(r):
            if corrente:
                fasce.append(corrente)
                chiude.append(sopra)
            corrente, sopra = [], coperte(r)
        else:
            corrente.append([r[tagli[k] + 1 : tagli[k + 1]] for k in range(n)])
    if corrente:
        fasce.append(corrente)
        chiude.append(sopra)
    tab = [[""] * n for _ in fasce]
    riunite = []
    for k in range(n):
        inizio = 0
        for f in range(1, len(fasce) + 1):
            if f == len(fasce) or k in chiude[f]:
                t, q = _unisci([p[k] for gr in fasce[inizio:f] for p in gr])
                tab[inizio][k] = t
                riunite += q
                inizio = f
    for j in (n - 1, 0):
        if all(not r[j] for r in tab):
            for r in tab:
                del r[j]
    return [r for r in tab if any(r)], riunite, 0


_TESTI_PDF: dict = {}


def _parole(s: str) -> list[str]:
    import unicodedata

    s = re.sub(r"(\w)-[ \t]*\r?\n[ \t]*(\w)", r"\1\2", s)
    out = []
    for x in s.split():
        x = unicodedata.normalize("NFKD", x.lower())
        x = re.sub(r"[\W_]+", "", "".join(c for c in x if not unicodedata.combining(c)))
        if x:
            out.append(x)
    return out


def _parole_pdf(pdf, pagine) -> list[str]:
    chiave = (str(pdf), tuple(pagine))
    if chiave not in _TESTI_PDF:
        import pypdfium2 as pdfium

        d = pdfium.PdfDocument(str(pdf))
        try:
            testo = "\n".join(d[k - 1].get_textpage().get_text_range() for k in range(pagine[0], pagine[1] + 1))
        finally:
            d.close()
        _TESTI_PDF[chiave] = _parole(testo)
    return _TESTI_PDF[chiave]


def _nel_testo(cella: list[str], testo: list[str], finestra: int) -> bool:
    prima = cella[0]
    for inizio in (i for i, w in enumerate(testo) if prima.startswith(w) or w.startswith(prima)):
        j, ci, ok = inizio, 0, True
        while ci < len(cella):
            trovata = False
            for k in range(j, min(len(testo), j + finestra + 1)):
                for a in (1, 2, 3):
                    for b in (1, 2, 3):
                        if "".join(cella[ci : ci + a]) == "".join(testo[k : k + b]):
                            j, ci, trovata = k + b, ci + a, True
                            break
                    if trovata:
                        break
                if trovata:
                    break
            if not trovata:
                ok = False
                break
        if ok:
            return True
    return False


def pdf_seconda_lettura(atto: str):
    import hashlib
    from pathlib import Path

    atti = _cfg()["seconda_lettura"]["atti"]
    if atto not in atti:
        return None
    voce = atti[atto]
    f = Path(voce["pdf"])
    if not f.is_file():
        pdf_assente(f)
        return None
    if hashlib.sha256(f.read_bytes()).hexdigest() != voce["sha256"]:
        raise ValueError("%s: il PDF %s della seconda lettura non ha lo sha256 della configurazione" % (atto, f))
    return f, voce


def seconda_lettura(atto: str, dove: str, celle: list[list[str]], forma: str, intestazione: int = 0) -> dict:
    c = _cfg()["seconda_lettura"]
    trovato = pdf_seconda_lettura(atto)
    num = dove[len("all-") :]
    if trovato is not None and num not in trovato[1]["allegati"]:
        num = num.split("/")[0]
    if trovato is None or num not in trovato[1]["allegati"]:
        return {
            "pdf": None,
            "motivo": "nessun PDF in configurazione (tabelle_caratteri.seconda_lettura) per %s %s" % (atto, dove),
        }
    pdf, voce = trovato
    pagine = voce["allegati"][num]
    testo = _parole_pdf(pdf, pagine)
    ritrovate, corte, non = 0, 0, []
    if forma == "numerica":
        for i, riga in enumerate(celle):
            w = _parole(" ".join(riga))
            if not w or i < intestazione:
                continue
            if _nel_testo(w, testo, c["finestra_riga"]):
                ritrovate += 1
            else:
                non.append({"riga": i + 1, "colonna": None, "testo": " | ".join(riga)})
    for i, riga in enumerate(celle):
        if forma != "numerica" or i < intestazione:
            for j, x in enumerate(riga):
                w = _parole(x)
                if not w:
                    continue
                if len("".join(w)) < c["cella_corta"]:
                    corte += 1
                elif _nel_testo(w, testo, c["finestra_parole"]):
                    ritrovate += 1
                else:
                    non.append({"riga": i + 1, "colonna": j + 1, "testo": x})
    return {
        "pdf": pdf.name,
        "pagine": pagine,
        "unita": "righe" if forma == "numerica" else "celle",
        "ritrovate": ritrovate,
        "corte": corte,
        "non_ritrovate": non,
        "nota": voce["nota"] if "nota" in voce else None,
    }


def _valore(x: str) -> bool:
    return re.fullmatch(_cfg()["valore_numerico"], x) is not None


def _senza_marcatori_testo(r: str) -> str:
    return _spazi(re.sub(r"\(\(|\)\)", " ", r))


def _coda(r: str) -> tuple[str, list[str]] | None:
    if "|" in r:
        return None
    t = _senza_marcatori_testo(r).split(" ")
    k = len(t)
    while k > 0 and _valore(t[k - 1]):
        k -= 1
    if k == len(t) or k == 0 or not any(re.search(r"\d", x) for x in t[k:]):
        return None
    if k > _cfg()["etichetta_parole"] or re.search(r"[,;:]$", t[k - 1]):
        return None
    return " ".join(t[:k]), t[k:]


def _intestazione(r: str, m: int) -> list[str] | None:
    if "|" in r:
        return None
    t = _senza_marcatori_testo(r).split(" ")
    if any(_valore(x) for x in t) or any(re.search(r"[,;:.]$", x) for x in t):
        return None
    if len(t) == m + 1:
        return t
    if len(t) == m:
        return [""] + t
    return None


def _numeriche(righe: list[str], i: int) -> tuple[int, list[list[str]], list[str], int] | None:
    c = _cfg()
    righe_t, fonte, j = [], [], i
    while j < len(righe):
        cd = _coda(righe[j])
        if cd is not None:
            righe_t.append(cd)
            fonte.append(righe[j])
            j += 1
            continue
        dopo = _coda(righe[j + 1]) if j + 1 < len(righe) else None
        if (
            dopo is not None
            and re.match(r"[a-zà-ÿ)=<>≤≥]", dopo[0])
            and "|" not in righe[j]
            and len(_senza_marcatori_testo(righe[j]).split(" ")) <= c["etichetta_spezzata_parole"]
        ):
            righe_t.append((_senza_marcatori_testo(righe[j]) + " " + dopo[0], dopo[1]))
            fonte += [righe[j], righe[j + 1]]
            j += 2
            continue
        break
    if len(righe_t) < c["righe_numeriche_minime"]:
        return None
    forti = sum(1 for _, v in righe_t if len(v) >= 2 or any(re.search(c["valore_forte"], x) for x in v))
    if forti * 2 < len(righe_t) and len(righe_t) < c["righe_numeriche_deboli_minime"]:
        return None
    m = Counter(len(v) for _, v in righe_t).most_common(1)[0][0]
    celle, meno = [], 0
    for et, v in righe_t:
        if len(v) > m:
            et, v = et + " " + " ".join(v[: len(v) - m]), v[len(v) - m :]
        elif len(v) < m:
            meno += 1
            v = [""] * (m - len(v)) + v
        celle.append([et] + v)
    return j, celle, fonte, meno


def _senza_marcatori(r: str) -> str:
    r = re.sub(r"^(\s*)\(\((?=[+|=-])", r"\1  ", r)
    return re.sub(r"(?<=[+|=-])\)\)\s*$", "", r)


def _apre_apparato(righe: list[str], k: int) -> bool:
    dopo = next((x.strip() for x in righe[k + 1 :] if x.strip()), "")
    return any(re.match(p, dopo) for p in carica()["normattiva"]["apparato_dopo_trattini"]) or "AGGIORNAMENTO" in dopo


def voci(righe: list[str]) -> list[tuple]:
    originali, righe = righe, [_senza_marcatori(r.expandtabs(8)) for r in righe]
    out, i = [], 0
    while i < len(righe):
        r = righe[i]
        if "|" in r or _separatore(r):
            j = i
            while j < len(righe) and ("|" in righe[j] or _separatore(righe[j])):
                j += 1
            while (
                j - i >= 2
                and _separatore(righe[j - 1])
                and (
                    _apre_apparato(righe, j - 1)
                    or ("+" in righe[j - 2] and "+" not in righe[j - 1] and _separatore(righe[j - 2]))
                )
            ):
                j -= 1
            blocco = righe[i:j]
            seps = [x for x in blocco if _separatore(x)]
            if len(seps) >= 2 and len(blocco) - len(seps) >= 1:
                forma = "griglia" if any("+" in x for x in seps) else "barre"
                info = {"forma": forma, "righe": [x.rstrip() for x in blocco], "bordi": [_spazi(x) for x in seps]}
                try:
                    celle, riunite, riallineate = (_griglia if forma == "griglia" else _barre)(blocco)
                    if not any(x for rr in celle for x in rr):
                        raise NonTabella("tabella senza testo nelle celle")
                    if len(celle) == 1 and len([x for x in celle[0] if x]) == 1:
                        out.append(("riga", next(x for x in celle[0] if x)))
                        out.append(("riquadro", dict(info, forma="riquadro")))
                    else:
                        out.append(
                            (
                                "tabella",
                                celle,
                                dict(info, parole_riunite=riunite, righe_riallineate=riallineate, intestazione=0),
                            )
                        )
                except NonTabella as e:
                    out += [("riga", _spazi(x)) for x in originali[i:j]]
                    out.append(("non_tabella", str(e), [x.rstrip() for x in blocco]))
                i = j
                continue
        num = _numeriche(righe, i)
        if num is not None:
            j, celle, fonte, meno = num
            m = len(celle[0]) - 1
            testa = []
            for _ in range(2):
                if out and out[-1][0] == "riga":
                    t = _intestazione(out[-1][1], m)
                    if t is not None and (not testa or t[0] or testa[0][0]):
                        testa.insert(0, t)
                        out.pop()
                        continue
                break
            out.append(
                (
                    "tabella",
                    testa + celle,
                    {
                        "forma": "numerica",
                        "righe": [" ".join(x) for x in testa] + [x.rstrip() for x in fonte],
                        "bordi": [],
                        "parole_riunite": [],
                        "righe_riallineate": 0,
                        "intestazione": len(testa),
                        "righe_con_valori_in_meno": meno,
                    },
                )
            )
            i = j
            continue
        out.append(("riga", _spazi(originali[i])))
        i += 1
    return out
