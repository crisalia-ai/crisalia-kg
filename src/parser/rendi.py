"""Markdown rendering of an act, generated only from its JSON."""

from __future__ import annotations

import re

from parser.config import carica

LIVELLO = {"libro": 2, "parte": 2, "titolo": 2, "capo": 3, "sezione": 4, "allegato": 2}
ABROGATO = "(abrogato)"
STRUTTURALI = ("libro", "parte", "titolo", "capo", "sezione", "articolo", "allegato")
NEGLI_ALLEGATI = ("punto", "numero", "lettera", "trattino", "parte", "capo", "sezione")


def _cella(s: str) -> str:
    return (s or "").replace("|", "\\|").replace("\n", " ")


def _tabella(celle) -> list[str]:
    if not celle:
        return []
    larg = max(len(r) for r in celle)
    righe = [list(r) + [""] * (larg - len(r)) for r in celle]
    out = ["| " + " | ".join(_cella(c) for c in righe[0]) + " |", "|" + "---|" * larg]
    out += ["| " + " | ".join(_cella(c) for c in r) + " |" for r in righe[1:]]
    return out + [""]


def _etichetta(n) -> str:
    return (n.get("etichetta") or n.get("etichetta_generata") or "").strip()


def _etichetta_abrogata(n) -> str:
    e = _etichetta(n)
    if e or not n.get("num") or n["tipo"] == "paragrafo":
        return e
    t = n["tipo"]
    if t == "comma":
        return n["num"] + "."
    if t in ("lettera", "numero"):
        return n["num"] + ")"
    if t == "articolo":
        return "Art. %s" % n["num"]
    return "%s %s" % (t.capitalize(), n["num"])


def _data(iso: str) -> str:
    a, m, g = iso.split("-")
    return "%s/%s/%s" % (g, m, a)


def sigla(atto_id: str) -> str:
    sigle = carica()["rendi"]["sigle"]
    m = re.match(r"^([a-z]+)-(\d{4})-(\d{2})-(\d{2})(?:-[a-z]+)?$", atto_id) or re.match(
        r"^([a-z]+)-(\d{4})-(\d+)$", atto_id
    )
    if not m or m.group(1) not in sigle:
        raise ValueError("sigla non ricavabile per l'atto %r (configs: rendi.sigle)" % atto_id)
    if m.lastindex == 4:
        return "%s %s/%s/%s" % (sigle[m.group(1)], m.group(4), m.group(3), m.group(2))
    return "%s %s/%s" % (sigle[m.group(1)], m.group(3), m.group(2))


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


def estremi_atto(e: dict) -> str:
    sigle = carica()["rendi"]["sigle"]
    if e.get("tipo") not in sigle:
        raise ValueError("tipo d'atto senza sigla: %r (configs: rendi.sigle)" % e.get("tipo"))
    out = sigle[e["tipo"]]
    if e.get("data"):
        a, m, g = (int(x) for x in e["data"].split("-"))
        out += " %s %s %d" % ("1°" if g == 1 else str(g), MESI[m - 1], a)
    if e.get("numero") not in (None, ""):
        out += ", n. %s" % e["numero"]
    return out


def riga_di_stato(v: dict) -> str:
    dove = ", ".join(
        x
        for x in [
            sigla(v["abrogato_da"]) if v.get("abrogato_da") else "",
            "art. %s" % v["articolo_abrogante"] if v.get("articolo_abrogante") else "",
        ]
        if x
    )
    t = "Abrogato dal %s" % _data(v["data_abrogazione"]) if v.get("data_abrogazione") else "Abrogato"
    return t + (" (%s)" % dove if dove else "")


class _Resa:
    def __init__(self, doc: dict):
        self.out: list[str] = []
        self.stato: set[int] = set()
        va = doc.get("vigenza") or {}
        self.atto_abrogato = va.get("stato") == "abrogato"
        self.data_atto = va.get("data_abrogazione")

    def abrogata(self, n) -> bool:
        v = n.get("vigenza") or {}
        if v.get("stato") != "abrogato":
            return False
        if not self.atto_abrogato:
            return True
        d = v.get("data_abrogazione")
        return not (d and self.data_atto and d >= self.data_atto)

    def riga(self, s: str, di_stato: bool = False):
        if di_stato:
            self.stato.add(len(self.out))
        self.out += [s, ""]

    def nodo(self, n, prof, in_allegato=False):
        t = n["tipo"]
        ab = self.abrogata(n)
        if in_allegato and t in NEGLI_ALLEGATI:
            if not n.get("implicito"):
                et = _etichetta_abrogata(n) if ab else _etichetta(n)
                testo = " ".join(
                    x for x in [et, None if ab else n.get("rubrica"), ABROGATO if ab else n.get("testo") or ""] if x
                ).strip()
                if testo:
                    self.riga(testo, ab)
            for f in n["figli"]:
                if not ab or (f["tipo"] in NEGLI_ALLEGATI and (f.get("vigenza") or {}).get("stato") != "abrogato"):
                    self.nodo(f, prof, True)
            return
        if vuota(n) and not ab:
            return
        if t in LIVELLO or t == "articolo":
            if t == "articolo":
                et = _etichetta(n) or "Art. %s" % n["num"]
                liv = 4
            else:
                et = _etichetta(n) or (t.capitalize() + " " + n["num"] if t == "allegato" else "")
                liv = LIVELLO[t]
            parti = [et or _etichetta_abrogata(n), ABROGATO] if ab else [et, n.get("rubrica") or ""]
            testa = " ".join(x for x in parti if x).strip()
            if testa:
                self.riga("#" * min(6, liv + prof) + " " + testa, ab)
        elif t in ("comma", "lettera", "numero", "paragrafo"):
            rientro = {"comma": "", "lettera": "    - ", "numero": "        - ", "paragrafo": ""}[t]
            et = _etichetta_abrogata(n) if ab else _etichetta(n)
            testo = " ".join(x for x in [et, ABROGATO if ab else n.get("testo") or ""] if x).strip()
            if testo:
                self.riga(rientro + testo, ab)
        elif t == "novella":
            righe = (
                [f["testo"] for f in n["figli"]]
                if n["figli"]
                else [r for r in (n.get("testo") or "").split("\n") if r.strip()]
            )
            for k, r in enumerate(righe):
                self.out += ["> " + r] + ([">"] if k + 1 < len(righe) else [""])
        elif t == "figura":
            if not n["file"]:
                raise ValueError("figura %s senza file" % n["id"])
            self.riga("![%s](%s)" % ((n["didascalia"] or "").replace("]", "\\]"), n["file"]))
        elif t == "tabella":
            self.out += _tabella(n.get("celle"))
        for f in [] if t == "novella" else n["figli"]:
            if not ab or (f["tipo"] in STRUTTURALI and (f.get("vigenza") or {}).get("stato") != "abrogato"):
                self.nodo(f, prof, in_allegato or t == "allegato")


def vuota(n) -> bool:
    return (
        n["tipo"] in ("allegato", "libro", "parte", "titolo", "capo", "sezione")
        and not n["figli"]
        and not n.get("testo")
    )


def _rendi(doc: dict) -> tuple[list[str], set[int]]:
    r = _Resa(doc)
    r.riga("# " + estremi_atto(doc["estremi"]))
    if doc["estremi"].get("titolo"):
        r.riga(doc["estremi"]["titolo"])
    if r.atto_abrogato:
        r.riga(riga_di_stato(doc["vigenza"]), True)
    for n in doc["partizioni"]:
        r.nodo(n, 0)
    for n in doc["allegati"]:
        r.nodo(n, 0)
    while r.out and r.out[-1] == "":
        r.out.pop()
    return r.out, r.stato


def in_markdown(doc: dict) -> str:
    return "\n".join(_rendi(doc)[0]) + "\n"


def righe_di_stato(doc: dict) -> set[str]:
    out, idx = _rendi(doc)
    return {out[i] for i in idx}
