"""Recovers a paragraph cut in the AKN text from the text of the amending act, only when the gap is proven."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher


def chiave(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return re.sub(r"[^0-9a-z]+", "", "".join(c for c in s if not unicodedata.combining(c)))


def parole(s: str) -> list[tuple[str, int, int]]:
    return [(chiave(m.group()), m.start(), m.end()) for m in re.finditer(r"[^\W_]+", s) if chiave(m.group())]


def segmento_comma(testo: str, comma: str, prime: list[str], parole_rinvio: list[str]) -> str:
    pp = parole(testo)
    ks = [k for k, _, _ in pp]
    n = len(prime)
    inizi = [
        i
        for i in range(len(pp) - n)
        if ks[i] == chiave(comma) and ks[i + 1 : i + 1 + n] == prime and testo[pp[i][2] : pp[i][2] + 1] == "."
    ]
    if len(inizi) != 1:
        raise ValueError("comma %s: %d inizi nella citazione" % (comma, len(inizi)))
    i0 = inizi[0]
    inizio = pp[i0 + 1][1]
    dopo = str(int(re.match(r"\d+", comma).group()) + 1)
    m = re.compile(r"\n\s*(?:Art\.|%s\.\s+[A-ZÀ-Ý])" % dopo).search(testo, inizio)
    fine = m.start() if m else len(testo)
    rinvio = {chiave(p) for p in parole_rinvio}
    for j in range(i0 + 1, len(pp) - 1):
        if pp[j][1] >= fine:
            break
        if ks[j] == dopo and re.match(r"\.\s+[A-ZÀ-Ý]", testo[pp[j][2] : pp[j][2] + 3]) and ks[j - 1] not in rinvio:
            fine = pp[j][1]
            break
    return testo[inizio:fine].strip()


def sostituisci_parole(vecchio: str, istruzione: str, modello: str) -> str:
    m = re.search(modello, istruzione)
    if m is None:
        raise ValueError("nessuna sostituzione di parole in «%s»" % istruzione[:120])
    if vecchio.count(m.group("vecchie")) != 1:
        raise ValueError(
            "«%s» sta %d volte nel testo vecchio" % (m.group("vecchie"), vecchio.count(m.group("vecchie")))
        )
    return vecchio.replace(m.group("vecchie"), m.group("nuove"))


def coda(akn: str, prescritto: str, soglia: float, coda_massima: int) -> tuple[str, int]:
    pa, pt = parole(akn), parole(prescritto)
    sm = SequenceMatcher(None, [k for k, _, _ in pa], [k for k, _, _ in pt], autojunk=False)
    blocchi = [b for b in sm.get_matching_blocks() if b.size]
    if not blocchi:
        raise ValueError("nessuna parola in comune fra l'AKN e il testo prescritto")
    ritrovate = sum(b.size for b in blocchi)
    if ritrovate < soglia * len(pa):
        raise ValueError("solo %d parole dell'AKN su %d nel testo prescritto" % (ritrovate, len(pa)))
    ultimo = blocchi[-1]
    if len(pa) - (ultimo.a + ultimo.size) > coda_massima:
        raise ValueError("%d parole dell'AKN dopo l'ultima ritrovata" % (len(pa) - ultimo.a - ultimo.size))
    k = pt[ultimo.b + ultimo.size - 1][2]
    return prescritto[k:], k


def dividi_lettere(testo: str) -> tuple[str, list[tuple[str, str]]]:
    m = re.search(r":\s+a\)\s", testo)
    if m is None:
        return testo, []
    alinea, resto, lettere = testo[: m.start() + 1], testo[m.end() :], []
    lettera = "a"
    while True:
        succ = chr(ord(lettera) + 1)
        n = re.search(r";\s+%s\)\s" % succ, resto)
        if n is None:
            lettere.append((lettera, resto.strip()))
            return alinea, lettere
        lettere.append((lettera, resto[: n.start() + 1].strip()))
        resto, lettera = resto[n.end() :], succ


def nella_seconda_fonte(prescritto: str, inizio_coda: int, testo_fonte: str, parole_prima: int) -> bool:
    prima = [p for p in parole(prescritto) if p[2] <= inizio_coda]
    da = prima[-parole_prima][1] if len(prima) >= parole_prima else 0
    return chiave(testo_fonte).count(chiave(prescritto[da:])) == 1
