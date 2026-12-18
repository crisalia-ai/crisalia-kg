"""Chooses the target of citations towards canonical ids shared by several acts, by date and context."""

import collections
import re

MESI = {
    m: i + 1
    for i, m in enumerate(
        (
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
    )
}
RX_DATA_LETTERE = re.compile(r"(?<!\d)(\d{1,2})\s*(?:°|º)?\s+(%s)\s+(\d{4})(?!\d)" % "|".join(MESI), re.I)
RX_DATA_CIFRE = re.compile(r"(?<!\d)(\d{1,2})[/.](\d{1,2})[/.](\d{4})(?!\d)")
REGOLE = ("codice", "autocitazione", "data_scritta", "data_citante", "partizione")


def iso(d):
    d = (d or "").strip()
    if re.fullmatch(r"\d{8}", d):
        return "%s-%s-%s" % (d[:4], d[4:6], d[6:])
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        return d
    return None


def date_scritte(forme) -> set:
    out = set()
    for f in forme or []:
        for g, m, a in RX_DATA_LETTERE.findall(f or ""):
            out.add("%s-%02d-%02d" % (a, MESI[m.lower()], int(g)))
        for g, m, a in RX_DATA_CIFRE.findall(f or ""):
            if 1 <= int(m) <= 12 and 1 <= int(g) <= 31:
                out.add("%s-%02d-%02d" % (a, int(m), int(g)))
    return out


def gruppi_da_duplicati(duplicati: list, primo: dict) -> dict:
    g = collections.OrderedDict()
    for d in duplicati:
        c = d["id_canonico"]
        if c not in g:
            g[c] = [{"id": c, "codice": primo.get(c) or "", "data": iso(d.get("data_atto_primo"))}]
        g[c].append({"id": d["id"], "codice": d.get("codice") or "", "data": iso(d.get("data_atto"))})
    return g


def assegna(citante: str, data_citante, c: dict, cands: list, risolvi_in, livello: str):
    rimasti = list(cands)

    def restringi(tieni):
        nonlocal rimasti
        nuovi = [x for x in rimasti if tieni(x)]
        if nuovi:
            rimasti = nuovi
        return len(rimasti) == 1

    forme = [f for f in (c.get("forme") or []) if f]
    testo = " ".join(forme)
    date = date_scritte(forme)
    limite = iso(c.get("dal")) or iso(data_citante)
    prove = (
        (
            "codice",
            lambda x: (
                bool(x["codice"])
                and re.search(r"(?<![0-9A-Z])%s(?![0-9A-Z])" % re.escape(x["codice"]), testo) is not None
            ),
        ),
        ("autocitazione", lambda x: x["id"] == citante),
        ("data_scritta", lambda x: bool(date) and x["data"] in date),
        ("data_citante", lambda x: not (limite and x["data"] and x["data"] > limite)),
        ("partizione", lambda x: livello != "atto" and risolvi_in(x["id"])[2] == "risolta"),
    )
    for nome, tieni in prove:
        if restringi(tieni):
            return rimasti[0]["id"], nome, [x["id"] for x in cands]
    return None, "ambiguo", [x["id"] for x in rimasti]


def risolvi_con_ripetuti(storici, gruppi: dict, data_di: dict, solo_atti=None):
    from grafo import citazioni as C
    from ricerca_normattiva.storicizza import rf_da_frammento

    tutti = list(storici)
    ids, atti = set(), set()
    for s in tutti:
        atti.add(s["atto"])
        ids.update(s["partizioni"].keys())
    if solo_atti is not None:
        atti &= set(solo_atti)
    occ, stati, ass = [], collections.Counter(), collections.Counter()
    for s in tutti:
        for c in s["citazioni"]:
            if not c["atto_citato"]:
                stati["href_non_riconosciuto"] += 1
                continue
            rf = rf_da_frammento(c["atto_citato"], c["frammento"])
            dest, liv, stato, rif = C.risolvi(rf, ids, atti)
            forma = (c["forme"] or [None])[0]
            cands = gruppi.get(c["atto_citato"])
            if not cands:
                stati[stato] += 1
                ass["unico"] += 1
                occ.append(
                    (
                        c["partizione"],
                        dest,
                        liv,
                        stato,
                        rif,
                        forma,
                        c["dal"],
                        c["al"],
                        "unico",
                        [],
                        c.get("origine"),
                        c.get("motivo_da_atto"),
                        c.get("origine_testo"),
                    )
                )
                continue
            cache = {}

            def ris(x, rf=rf):
                if x not in cache:
                    cache[x] = C.risolvi(dict(rf, ref_id=x), ids, atti)
                return cache[x]

            scelto, regola, cand_ids = assegna(s["atto"], data_di.get(s["atto"]), c, cands, ris, liv)
            ass[regola] += 1
            if scelto is None:
                stati["ambiguo"] += 1
                occ.append(
                    (
                        c["partizione"],
                        dest,
                        liv,
                        "ambiguo",
                        rif,
                        forma,
                        c["dal"],
                        c["al"],
                        "ambiguo",
                        cand_ids,
                        c.get("origine"),
                        c.get("motivo_da_atto"),
                        c.get("origine_testo"),
                    )
                )
                continue
            dest, liv, stato, rif = ris(scelto)
            stati[stato] += 1
            occ.append(
                (
                    c["partizione"],
                    dest,
                    liv,
                    stato,
                    rif,
                    forma,
                    c["dal"],
                    c["al"],
                    regola,
                    cand_ids,
                    c.get("origine"),
                    c.get("motivo_da_atto"),
                    c.get("origine_testo"),
                )
            )
    return occ, stati, ass
