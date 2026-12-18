"""Text normalisation: accents written with an apostrophe, spacing before punctuation, quotes."""

from __future__ import annotations

import re
from collections import Counter

from parser.config import carica

_LETTERA = "A-Za-zÀ-ÖØ-öø-ÿ"
_GRAVE = {"a": "à", "e": "è", "i": "ì", "o": "ò", "u": "ù"}
_ACUTO = {"e": "é"}


def _regole():
    c = carica()["accenti"]
    apostrofi = "".join(re.escape(a) for a in c["apostrofi"])
    rx = re.compile(r"(?<![%s])([%s]+)([%s])(?![%s0-9])" % (_LETTERA, _LETTERA, apostrofi, _LETTERA))
    apertura = re.compile(r"(?:^|(?<=[\s(«\"“\[]))([%s])(?=[%s])" % (apostrofi, _LETTERA))
    finali = tuple(f.lower() for f in c["acuto_finali"])
    invariati = {i.lower().replace("’", "'") for i in c["invariati"]}
    esclusi = {i.lower().replace("’", "'") for i in c["da_non_normalizzare"]}
    return rx, apertura, finali, invariati, esclusi


def _forme():
    c = carica()["accenti"]
    return {k.lower(): v for k, v in c["forme"].items()}, list(c["eccezioni_forme"])


def _accenta(parola: str, finali: tuple) -> str:
    v = parola[-1]
    tab = _ACUTO if v.lower() == "e" and parola.lower().endswith(finali) else _GRAVE
    nuova = tab[v.lower()]
    return parola[:-1] + (nuova.upper() if v.isupper() else nuova)


def _candidati(testo: str):
    rx, apertura, finali, invariati, esclusi = _regole()
    aperture = [(m.start(), m.group(1)) for m in apertura.finditer(testo)]
    chiusi = set()
    for m in rx.finditer(testo):
        parola, apo = m.group(1), m.group(2)
        if parola[-1].lower() not in _GRAVE:
            continue
        forma = (parola + "'").lower()
        if forma in invariati:
            yield m, "invariato"
            continue
        aperta = [p for p, a in aperture if a == apo and p < m.start() and p not in chiusi and m.start() - p < 300]
        if aperta:
            chiusi.add(aperta[-1])
            yield m, "citazione"
            continue
        if forma in esclusi:
            yield m, "escluso"
            continue
        forme, eccezioni = _forme()
        if forma in forme and any(
            x.start() <= m.start() < x.end() for e in eccezioni for x in re.finditer(re.escape(e), testo)
        ):
            yield m, "escluso"
            continue
        yield m, "sostituisci"


def spazi_punteggiatura(testo: str) -> tuple[str, int]:
    if not testo:
        return testo, 0
    return re.subn(carica()["spazi_punteggiatura"], "", testo)


def normalizza_accenti(testo: str) -> tuple[str, int]:
    if not testo:
        return testo, 0
    finali = _regole()[2]
    out, fine, n = [], 0, 0
    for m, azione in _candidati(testo):
        if azione != "sostituisci":
            continue
        out.append(testo[fine : m.start()])
        forma = (m.group(1) + "'").lower()
        forme = _forme()[0]
        if forma in forme:
            r = forme[forma]
            if m.group(1).isupper() and len(m.group(1)) > 1:
                r = r.upper()
            elif m.group(1)[0].isupper():
                r = r[0].upper() + r[1:]
            out.append(r)
        else:
            out.append(_accenta(m.group(1), finali))
        fine = m.end()
        n += 1
    out.append(testo[fine:])
    return "".join(out), n


def forme_escluse(testo: str) -> Counter:
    return Counter((m.group(1) + "'").lower() for m, azione in _candidati(testo or "") if azione == "escluso")
