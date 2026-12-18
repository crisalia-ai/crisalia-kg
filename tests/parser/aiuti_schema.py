"""Helpers that build documents of the output schema for the tests."""

from parser.schema import VERSIONE, costruisci_id

VIGENTE = {"stato": "vigente", "data_testo": "2020-01-01", "abrogato_da": None}


def albero(atto_id, spec, percorso=()):
    out = []
    for tipo, num, campi, figli in spec:
        p = list(percorso) + [(tipo, num)]
        n = {"id": costruisci_id(atto_id, p), "tipo": tipo, "num": num, "figli": albero(atto_id, figli, p)}
        if tipo in ("articolo", "allegato"):
            n["vigenza"] = dict(VIGENTE)
        n.update(campi)
        out.append(n)
    return out


def documento(spec, allegati=(), perimetro="completo", atto_id="dpr-1955-547"):
    return {
        "id": atto_id,
        "schema": VERSIONE,
        "tipo_documento": "atto_normativo",
        "estremi": {
            "tipo": "dpr",
            "numero": 547,
            "anno": 1955,
            "data": "1955-04-27",
            "titolo": "Norme per la prevenzione degli infortuni sul lavoro",
        },
        "sorgente": {"scelta": "akn"},
        "perimetro": {"tipo": perimetro},
        "partizioni": albero(atto_id, spec),
        "allegati": albero(atto_id, list(allegati)),
    }
