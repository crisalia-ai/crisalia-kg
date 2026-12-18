"""Tests for `parser.schema`."""

import importlib.util

import pytest

SENZA_CLIENT = pytest.mark.skipif(
    importlib.util.find_spec("normattiva") is None,
    reason="the Normattiva search client (normattiva.normattiva_client) is not part of this repository",
)


def _c(t, x0, x1, top=10.0):
    return {"text": t, "x0": x0, "x1": x1, "top": top}


def _p18(t, x0, x1):
    return dict(_c(t, x0, x1), bottom=18)


def _w(t, x0, x1, top):
    return {"text": t, "x0": x0, "x1": x1, "top": top, "bottom": top + 8}


def _r(t, x0, x1, pagina=1, sx=48.0, dx=547.0, colonna=0):
    return {
        "testo": t,
        "x0": x0,
        "x1": x1,
        "top": 0,
        "pagina": pagina,
        "colonna": colonna,
        "margine_sx": sx,
        "margine_dx": dx,
        "indipendente": t,
    }


def _p(t, centrato=False, pagina=1, righe=None):
    return {"testo": t, "pagina": pagina, "centrato": centrato, "rientrato": True, "righe": righe or [t]}


def _ab(tess, rapid, x0, y0, x1, y1):
    return {"tesseract": tess, "rapidocr": rapid, "bbox": [x0, y0, x1, y1], "concorde": False}


def _nodo(id_, tipo, num, vigenza=None):
    n = {"id": id_, "tipo": tipo, "num": num, "figli": []}
    if tipo in ("articolo", "allegato"):
        n["vigenza"] = vigenza or {"stato": None, "data_testo": None, "abrogato_da": None}
    return n


def _doc_pdf(arts):
    return {
        "estremi": {"tipo": "dm", "numero": None, "anno": 2021, "data": "2021-09-01"},
        "partizioni": [_nodo("x/art-%s" % a, "articolo", a) for a in arts],
        "allegati": [],
        "perimetro": {"tipo": "completo", "criterio": None},
        "sorgente": {"codice_redazionale": "21A05589", "file": "gu.pdf", "sha256": "0" * 64},
        "_interno": {"pdf": {"data_gu": "2021-09-25"}},
    }


class _Client:
    def __init__(self, risposte):
        self.risposte = list(risposte)

    def _request(self, metodo, percorso, corpo):
        return self.risposte.pop(0)


class _Fonte:
    def __init__(self, risposte):
        self.c = _Client(risposte)

    def _nc(self):
        return self.c

    def _pausa(self):
        pass


class _FonteIndice:
    def __init__(self, risposte, indice=None):
        self.c = _Client(risposte)
        self.indice = indice or {}
        self.scartati = []

    def _nc(self):
        return self.c

    def _pausa(self):
        pass

    def _salva_indice(self):
        pass

    def scarta_voce(self, atto_id):
        self.scartati.append({"id": atto_id, "codice": self.indice.pop(atto_id)["codice"]})

    ricerche = []

    def akn(self, atto_id, vigenza=None):
        if self.xml is None:
            raise RuntimeError("AKN non scaricato")
        return self.xml, "20261003"

    xml = None


def _atto(numero=None):
    return {
        "id": "dm-2021-09-01",
        "denominazione_normattiva": "DECRETO",
        "estremi": {"tipo": "dm", "numero": numero, "anno": 2021, "data": "2021-09-01"},
    }


def _risultato(codice, numero, gu):
    return {
        "codiceRedazionale": codice,
        "numeroProvvedimento": numero,
        "annoProvvedimento": "2021",
        "dataEmanazione": "2021-09-01T00:00:00Z",
        "dataGU": gu,
    }


def test_schema_non_verificata_vuole_la_fonte():
    import copy

    from parser.schema import valida

    doc = {
        "id": "dm-2021-09-02",
        "schema": "1.0",
        "tipo_documento": "atto",
        "estremi": {"tipo": "dm", "numero": None, "anno": 2021, "data": "2021-09-02", "titolo": "Prova"},
        "sorgente": {"scelta": "pdf_nativo", "file": "gu.pdf", "sha256": "0" * 64},
        "perimetro": {"tipo": "completo", "criterio": None},
        "partizioni": [
            {
                "id": "dm-2021-09-02/art-1",
                "tipo": "articolo",
                "num": "1",
                "etichetta": "Art. 1.",
                "rubrica": None,
                "testo": None,
                "figli": [],
                "vigenza": {"stato": "non_verificata", "data_testo": "2021-10-04", "abrogato_da": None},
            }
        ],
        "allegati": [],
    }
    senza = valida(copy.deepcopy(doc))
    doc["partizioni"][0]["vigenza"]["fonte"] = "testo dal PDF gu.pdf; nessun riscontro su Normattiva"
    con = valida(doc)
    assert any("fonte" in str(x) for x in senza)
    assert not any("fonte" in str(x) for x in con)
