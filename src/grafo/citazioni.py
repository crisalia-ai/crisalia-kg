"""Resolves citations against the structure of the cited act and aggregates them into CITA relationships."""

import collections as C

from parser.schema import norm_num

STATI = ("risolta", "ripiego_comma", "ripiego_articolo", "ripiego_allegato", "non_risolta", "fuori_pacchetto")
LIVELLI = ("atto", "articolo", "comma", "lettera", "punto", "allegato")


def livello(rf: dict) -> str:
    a, co, al = rf.get("articolo"), rf.get("comma"), rf.get("allegato")
    if a and rf.get("lettera"):
        return "lettera"
    if a and co:
        return "comma"
    if a:
        return "articolo"
    if al and rf.get("punto"):
        return "punto"
    if al:
        return "allegato"
    return "atto"


def _sotto(rf: dict):
    a, co, al = rf.get("articolo"), rf.get("comma"), rf.get("allegato")
    if a:
        s = "art-%s" % norm_num("articolo", a)
        s += "/co-%s" % norm_num("comma", co) if co else ""
        return s + ("/lett-%s" % norm_num("lettera", rf["lettera"]) if rf.get("lettera") else "")
    if al:
        return "all-%s" % norm_num("allegato", al) + (
            "/pt-%s" % norm_num("punto", rf["punto"]) if rf.get("punto") else ""
        )
    return None


def _grezzo(rf: dict) -> str:
    a, co, al = rf.get("articolo"), rf.get("comma"), rf.get("allegato")
    parti = [
        x
        for x in (
            ("art-%s" % a) if a else None,
            ("co-%s" % co) if a and co else None,
            ("lett-%s" % rf["lettera"]) if a and rf.get("lettera") else None,
            ("all-%s" % al) if al and not a else None,
            ("pt-%s" % rf["punto"]) if al and not a and rf.get("punto") else None,
        )
        if x
    ]
    return "/".join(parti)


_INDICI = {}


def _indice(ids):
    k = id(ids)
    if k in _INDICI and _INDICI[k][0] is ids:
        return _INDICI[k][1]
    lett, pt = C.defaultdict(list), C.defaultdict(list)
    for p in ids:
        segs = p.split("/")
        if len(segs) < 3:
            continue
        ult = segs[-1]
        if ult.startswith("lett-") and segs[1].startswith("art-"):
            lett[("/".join(segs[:2]), ult)].append(p)
        elif ult.startswith("pt-") and segs[1].startswith("all-"):
            pt[("/".join(segs[:2]), ult)].append(p)
    _INDICI[k] = (ids, (lett, pt))
    return lett, pt


def risolvi(rf: dict, ids, atti_v51: set, alias_allegati=None):
    ref = rf["ref_id"]
    liv = livello(rf)
    if liv == "atto":
        return ref, "atto", "risolta", None
    if ref not in atti_v51:
        try:
            return ref, liv, "fuori_pacchetto", _sotto(rf)
        except ValueError:
            return ref, liv, "fuori_pacchetto", _grezzo(rf)
    try:
        sotto = _sotto(rf)
    except ValueError:
        return ref, liv, "non_risolta", _grezzo(rf)
    if alias_allegati and sotto.startswith("all-"):
        seg, _, resto = sotto.partition("/")
        reale = alias_allegati.get("%s/%s" % (ref, seg))
        if reale and "%s/%s" % (ref, seg) not in ids:
            sotto = reale.split("/", 1)[1] + ("/" + resto if resto else "")
    cand = "%s/%s" % (ref, sotto)
    if cand in ids:
        return cand, liv, "risolta", None
    if liv == "lettera":
        lett, _ = _indice(ids)
        art = "%s/%s" % (ref, sotto.split("/")[0])
        segl = sotto.rsplit("/", 1)[1]
        if not rf.get("comma"):
            u = lett.get((art, segl)) or []
            if len(u) == 1:
                return u[0], liv, "risolta", None
        else:
            co = cand.rsplit("/", 1)[0]
            if co in ids:
                return co, liv, "ripiego_comma", sotto
        if art in ids:
            return art, liv, "ripiego_articolo", sotto
        return ref, liv, "non_risolta", sotto
    if liv == "punto":
        _, pt = _indice(ids)
        al = "%s/%s" % (ref, sotto.split("/")[0])
        u = pt.get((al, sotto.rsplit("/", 1)[1])) or []
        if len(u) == 1:
            return u[0], liv, "risolta", None
        if al in ids:
            return al, liv, "ripiego_allegato", sotto
        return ref, liv, "non_risolta", sotto
    if liv == "comma":
        art = cand.rsplit("/co-", 1)[0]
        if art in ids:
            return art, liv, "ripiego_articolo", sotto
    return ref, liv, "non_risolta", sotto
