"""Readers of the sources; picks the reader of an act from the case or from the register of acts."""

from parser.config import carica


def atto_da_registro(atto_id: str) -> dict:
    for a in carica()["atti"]:
        if a["id"] == atto_id:
            return dict(a)
    raise KeyError("atto %s assente dal registro (configs/parser.yaml, atti)" % atto_id)


def contenitore_abrogato_prevale(doc: dict) -> list:
    cambi = []

    def rec(nodi, sopra, da):
        for n in nodi:
            v, qui = (n["vigenza"], n["id"]) if "vigenza" in n else (sopra, da)
            if "vigenza" in n and sopra is not None and sopra["stato"] == "abrogato" and v["stato"] != "abrogato":
                cambi.append({"id": n["id"], "prima": v, "contenitore": da})
                n["vigenza"] = dict(sopra)
                v, qui = n["vigenza"], da
            rec(n["figli"], v, qui)

    rec(doc["partizioni"] + doc["allegati"], doc["vigenza"] if "vigenza" in doc else None, doc["id"])
    if cambi:
        doc["_interno"]["vigenza_dal_contenitore"] = cambi
        for c in cambi:
            doc["_interno"]["dubbi"].append(
                {
                    "dove": c["id"],
                    "cosa": "vigenza «%s» dentro %s abrogato: vale quella del contenitore (regola A3)"
                    % (c["prima"]["stato"], c["contenitore"]),
                }
            )
    return cambi


def regole_dopo_la_lettura(doc: dict) -> list:
    cambi = contenitore_abrogato_prevale(doc)
    from parser import vigenza

    vigenza.articoli_annesso_solo_segnaposto(doc)
    return cambi


def leggi_atto(caso: dict) -> dict:
    doc = _leggi(caso)
    if doc["tipo_documento"] != "pubblicazione":
        regole_dopo_la_lettura(doc)
    return doc


def _leggi(caso: dict) -> dict:
    atto = atto_da_registro(caso["id"])
    sorgente = caso.get("sorgente") or atto["sorgente"]
    if sorgente == "akn":
        from parser.lettori import akn

        if atto.get("vigenza") and not caso.get("vigenza"):
            caso = dict(caso, vigenza=atto["vigenza"].replace("-", ""))
        return akn.leggi(atto, caso)
    raise NotImplementedError("nessun lettore per la sorgente %r" % sorgente)
