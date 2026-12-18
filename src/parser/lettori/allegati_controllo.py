"""Checks annex tables read from PDF on their identifiers and limit values."""

from __future__ import annotations

import re
from collections import Counter

from parser.config import carica


def _cfg():
    return carica()["allegati_grafici"]["controllo_indipendente"]


def cifra_cas(cas: str) -> bool:
    m = re.fullmatch(r"(\d{2,7})-(\d{2})-(\d)", cas.strip())
    if not m:
        return False
    cifre = (m.group(1) + m.group(2))[::-1]
    return sum((i + 1) * int(c) for i, c in enumerate(cifre)) % 10 == int(m.group(3))


def cifra_ce(ce: str) -> bool:
    m = re.fullmatch(r"(\d{3})-(\d{3})-(\d)", ce.strip())
    if not m:
        return False
    cifre = m.group(1) + m.group(2)
    return sum((i + 1) * int(c) for i, c in enumerate(cifre)) % 11 == int(m.group(3))


def colonne(celle: list[list[str]]) -> dict:
    c = _cfg()
    testa = celle[: c["righe_intestazione"]]
    out = {"cas": None, "ce": None, "unita": {}}
    for riga in testa:
        for j, x in enumerate(riga):
            x = (x or "").strip()
            if out["cas"] is None and re.search(c["colonna_cas"], x):
                out["cas"] = j
            if out["ce"] is None and re.search(c["colonna_ce"], x):
                out["ce"] = j
            for u in c["unita"]:
                if re.match(r"%s\b" % re.escape(u), x):
                    out["unita"][j] = u
    if out["cas"] is None or out["ce"] is None or not out["unita"]:
        from parser.normattiva import DatoMancante

        raise DatoMancante(
            "tabella senza colonna CAS, CE o unità riconosciuta (intestazione: %s): "
            "rivedere allegati_grafici.controllo_indipendente" % testa
        )
    return out


def nome_colonna(celle, j) -> str:
    n = _cfg()["righe_intestazione"]
    return " / ".join(x.strip() for x in (r[j] if j < len(r) else "" for r in celle[:n]) if x and x.strip())


def controlla_riga(riga: list[str], col: dict) -> list[dict]:
    c = _cfg()
    vuoto, valore = re.compile(c["vuoto"]), re.compile(c["valore"])
    fallite = []
    for chiave, prova, nome in (("cas", cifra_cas, "CAS"), ("ce", cifra_ce, "CE")):
        j = col[chiave]
        if j is None or j >= len(riga):
            continue
        x = (riga[j] or "").strip()
        if vuoto.fullmatch(x):
            continue
        if not prova(x):
            fallite.append(
                {
                    "colonna": j,
                    "valore": x,
                    "motivo": "numero %s con cifra di controllo non valida o formato non riconosciuto" % nome,
                }
            )
    for j, u in col["unita"].items():
        x = (riga[j] if j < len(riga) else "") or ""
        if not (vuoto.fullmatch(x.strip()) or valore.fullmatch(x.strip())):
            fallite.append(
                {"colonna": j, "valore": x, "motivo": "valore non coerente con l'unità %s della colonna" % u}
            )
    return fallite


def cas_nel_testo(righe_testo: list[str]) -> Counter:
    rx = re.compile(_cfg()["cas"])
    return Counter(m for r in righe_testo for m in rx.findall(r))


def righe_pagina(pdf, n: int) -> list[str]:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(str(pdf))
    try:
        return [r for r in re.split(r"[\r\n]+", doc[n - 1].get_textpage().get_text_range()) if r.strip()]
    finally:
        doc.close()


def prova_cifra(numero: str) -> str:
    m = re.fullmatch(r"(\d{3})-(\d{3})-(\d)", numero)
    if m:
        cifre = m.group(1) + m.group(2)
        s = sum((k + 1) * int(c) for k, c in enumerate(cifre))
        return "%s: %s = %d, %d mod 11 = %d, cifra %s: %s" % (
            numero,
            " + ".join("%s·%d" % (c, k + 1) for k, c in enumerate(cifre)),
            s,
            s,
            s % 11,
            m.group(3),
            "valida" if s % 11 == int(m.group(3)) else "non valida",
        )
    m = re.fullmatch(r"(\d{2,7})-(\d{2})-(\d)", numero)
    if m:
        cifre = (m.group(1) + m.group(2))[::-1]
        s = sum((k + 1) * int(c) for k, c in enumerate(cifre))
        return "%s: somma pesata da destra = %d, %d mod 10 = %d, cifra %s: %s" % (
            numero,
            s,
            s,
            s % 10,
            m.group(3),
            "valida" if s % 10 == int(m.group(3)) else "non valida",
        )
    return "%s: formato non riconosciuto" % numero


def correggi(contenuto: dict) -> list[dict]:
    fatte = []
    n_testa = _cfg()["righe_intestazione"]
    pagine = {el["pagina"] for el in contenuto["elementi"]}
    for c in _cfg().get("correzioni") or []:
        if c["pagina"] not in pagine:
            continue
        trovate = 0
        for el in contenuto["elementi"]:
            if el["tipo"] != "tabella" or el["pagina"] != c["pagina"]:
                continue
            for ir, riga in enumerate(el["celle"]):
                for j, x in enumerate(riga):
                    if (x or "").strip() == c["valore"]:
                        riga[j] = c["corretto"]
                        trovate += 1
                        fatte.append(
                            {
                                "pagina": c["pagina"],
                                "tabella": el.get("numero"),
                                "riga": ir + 1,
                                "cella": nome_colonna(el["celle"], j) if ir >= n_testa else "",
                                "valore_pdf": c["valore"],
                                "corretto": c["corretto"],
                                "decisione": c["decisione"],
                                "prova": [prova_cifra(c["valore"]), prova_cifra(c["corretto"])],
                            }
                        )
        if trovate != 1:
            raise ValueError(
                "correzione con %d celle invece di una: pagina %s, valore %s" % (trovate, c["pagina"], c["valore"])
            )
    return fatte


def applica(contenuto: dict, pdf) -> dict:
    n_testa = _cfg()["righe_intestazione"]
    rx = re.compile(_cfg()["cas"])
    esito = {
        "correzioni": correggi(contenuto),
        "righe_in_attesa": [],
        "cas_mancanti": [],
        "righe_controllate": 0,
        "righe_senza_cas": 0,
    }
    per_pagina = {}
    for el in contenuto["elementi"]:
        if el["tipo"] == "tabella":
            per_pagina.setdefault(el["pagina"], []).append(el)
    esito["pagine"] = []
    for pag, tabelle in sorted(per_pagina.items()):
        testo = righe_pagina(pdf, pag)
        fallite, mancanti = controlla_pagina(tabelle, testo)
        righe_cas = sum(
            1
            for t in tabelle
            for r in t["celle"][n_testa:]
            if colonne(t["celle"])["cas"] is not None and rx.fullmatch((r[colonne(t["celle"])["cas"]] or "").strip())
        )
        esito["pagine"].append(
            {
                "pagina": pag,
                "righe_tabella": sum(len(t["celle"]) - n_testa for t in tabelle),
                "righe_tabella_con_cas": righe_cas,
                "righe_testo_con_cas": sum(1 for r in testo if rx.search(r)),
            }
        )
        for f in fallite:
            t = tabelle[f["tabella"]]
            esito["righe_in_attesa"].append(
                {
                    "pagina": pag,
                    "tabella": t.get("numero"),
                    "riga": f["riga"] + 1,
                    "cella": f["cella"],
                    "valore": f["valore"],
                    "motivo": f["motivo"],
                    "riga_intera": t["celle"][f["riga"]],
                }
            )
        for it, t in enumerate(tabelle):
            col = colonne(t["celle"])
            for riga in t["celle"][n_testa:]:
                esito["righe_controllate"] += 1
                if col["cas"] is None or not rx.fullmatch((riga[col["cas"]] or "").strip()):
                    esito["righe_senza_cas"] += 1
        esito["cas_mancanti"] += [dict(m, pagina=pag) for m in mancanti]
    return esito


def controlla_pagina(tabelle: list[dict], righe_testo: list[str]) -> tuple[list[dict], list[dict]]:
    rx = re.compile(_cfg()["cas"])
    n_testa = _cfg()["righe_intestazione"]
    fallite, cas_tab, dove = [], Counter(), {}
    for it, t in enumerate(tabelle):
        col = colonne(t["celle"])
        for ir, riga in enumerate(t["celle"][n_testa:], n_testa):
            for f in controlla_riga(riga, col):
                fallite.append(
                    {
                        "tabella": it,
                        "riga": ir,
                        "cella": nome_colonna(t["celle"], f["colonna"]),
                        "valore": f["valore"],
                        "motivo": f["motivo"],
                    }
                )
            if col["cas"] is not None and col["cas"] < len(riga):
                x = (riga[col["cas"]] or "").strip()
                if rx.fullmatch(x):
                    cas_tab[x] += 1
                    dove.setdefault(x, []).append((it, ir, t["celle"]))
    testo = cas_nel_testo(righe_testo)
    for x, n in (cas_tab - testo).items():
        for it, ir, celle in dove[x]:
            fallite.append(
                {
                    "tabella": it,
                    "riga": ir,
                    "cella": nome_colonna(celle, colonne(celle)["cas"]),
                    "valore": x,
                    "motivo": "CAS presente %d volte nella tabella e %d nel testo della "
                    "pagina" % (cas_tab[x], testo[x]),
                }
            )
    mancanti = [
        {
            "valore": x,
            "motivo": "CAS nel testo della pagina (%d volte) e nella tabella %d volte" % (testo[x], cas_tab[x]),
        }
        for x in (testo - cas_tab)
    ]
    return fallite, mancanti
