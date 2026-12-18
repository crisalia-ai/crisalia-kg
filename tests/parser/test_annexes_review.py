"""Tests for `parser.lettori`, `parser.vigenza`, `parser.struttura`."""

import copy
import gc
import xml.etree.ElementTree as ET

from parser import lettori
from parser import vigenza as V
from parser.lettori import akn
from parser.struttura import Costruttore

A = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
ATTO = "rd-1900-1"
SEG = "((ARTICOLO ABROGATO DAL R.D. 5 AGOSTO 1938, N. 1009))"


def _lettore():
    class _V:
        data_espressione = "2026-10-03"

        def inseriti(self):
            return []

    L = object.__new__(akn.LettoreAKN)
    L.atto = {"id": "x", "profilo_ricerca": "attachment_articolo"}
    L.b = Costruttore("x")
    L.scelti = None
    L.sorgente, L.sorgente_scartata = [], []
    L.corrente = _V()
    L.vigenza_richiesta = None
    return L


def _attachments(*attach):
    return "".join(
        '<attachment><doc name="%s"><mainBody><paragraph><content><p>%s</p></content></paragraph></mainBody></doc>'
        "</attachment>" % (n, c)
        for n, c in attach
    )


def _radice(*attach):
    return ET.fromstring(
        '<akomaNtoso xmlns="%s"><act><attachments>%s</attachments></act></akomaNtoso>' % (A, _attachments(*attach))
    )


def _doc_con_id(L):
    cont = L.b.allegati[0]
    cont["id"] = "x/all-1"
    for f in cont["figli"]:
        f["id"] = "x/all-1/art-" + f["num"]
        for k, p in enumerate(f["figli"], 1):
            p["id"] = "%s/par-%d" % (f["id"], k)
    return {"id": "x", "partizioni": [], "allegati": [cont], "_interno": {}}


def test_il_lettore_tiene_il_riferimento_ai_nodi_registrati():
    L = _lettore()
    L._allegati(_radice(("Regolamento-art. 1", "Regolamento-art. 1 " + SEG)))
    a1 = L.b.allegati[0]["figli"][0]
    assert list(L._annessi_ss) == [id(a1)]
    assert L._annessi_ss_nodi[id(a1)] is a1


def test_un_nodo_tolto_dall_albero_non_lascia_il_suo_id_a_un_altro_dict():
    L = _lettore()
    L._allegati(
        _radice(
            ("Regolamento-art. 1", "Regolamento-art. 1 " + SEG), ("Regolamento-art. 2", "Regolamento-art. 2. Testo.")
        )
    )
    doc = _doc_con_id(L)
    chiave = next(iter(L._annessi_ss))
    cont = doc["allegati"][0]
    cont["figli"] = [f for f in cont["figli"] if id(f) != chiave]
    gc.collect()
    assert L._annessi_ss_nodi[chiave]["id"] == "x/all-1/art-1"
    nuovi = []
    for k in range(20000):
        n = {"id": "x/all-1/art-9%d" % k, "tipo": "articolo", "num": "9", "figli": []}
        nuovi.append(n)
        if id(n) == chiave:
            cont["figli"].append(n)
    L._dichiara_annessi_solo_segnaposto(doc)
    assert "annessi_solo_segnaposto" not in doc["_interno"]
    assert not any(id(n) == chiave for n in nuovi)


def test_un_nodo_ricostruito_con_lo_stesso_contenuto_non_e_quello_registrato():
    L = _lettore()
    L._allegati(_radice(("Regolamento-art. 1", "Regolamento-art. 1 " + SEG)))
    doc = _doc_con_id(L)
    cont = doc["allegati"][0]
    copia = copy.deepcopy(cont["figli"][0])
    cont["figli"][0] = copia
    L._dichiara_annessi_solo_segnaposto(doc)
    assert "annessi_solo_segnaposto" not in doc["_interno"]


def test_se_l_identita_non_e_piu_quella_registrata_il_nodo_non_si_dichiara():
    L = _lettore()
    L._allegati(_radice(("Regolamento-art. 1", "Regolamento-art. 1 " + SEG)))
    doc = _doc_con_id(L)
    chiave = next(iter(L._annessi_ss))
    altro = {"id": "x/all-1/art-1", "tipo": "articolo", "num": "1", "figli": []}
    L._annessi_ss_nodi[chiave] = altro
    L._dichiara_annessi_solo_segnaposto(doc)
    assert "annessi_solo_segnaposto" not in doc["_interno"]


def test_un_articolo_reso_come_paragrafo_non_si_registra():
    L = _lettore()
    cont = L.b.apri_allegato("9") or L.b.allegato
    L.b._usati.add((cont["_uid"], "articolo", "exta"))
    L._allegati(_radice(("Regolamento-art. 314/2", "Regolamento-art. 314/2 " + SEG)))
    assert cont["figli"] and {f["tipo"] for f in cont["figli"]} == {"paragrafo"}
    assert getattr(L, "_annessi_ss", {}) == {}


def test_il_segnaposto_vale_solo_in_maiuscolo_come_nei_file_di_riferimento():
    nome = "Regolamento-art. 7"
    assert V.segnaposto_solo_articolo_annesso([nome, SEG], nome, "7") is not None
    assert V.segnaposto_solo_articolo_annesso([nome, SEG.lower()], nome, "7") is None
    assert (
        V.segnaposto_solo_articolo_annesso([nome, "((Articolo abrogato dal R.D. 5 agosto 1938, n. 1009))"], nome, "7")
        is None
    )
    assert V.segnaposto_solo_articolo_annesso([nome, "((Provvedimento Soppresso))"], nome, "7") is None


class _Fonte:
    def __init__(self, xml, cartella):
        self.xml, self.cartella = xml, cartella
        self.indice = {ATTO: {"codice": "XYZ", "corrente": "20260101", "data_gu": "1900-01-01"}}

    def risolvi(self, atto):
        return self.indice[atto["id"]]

    def akn(self, atto_id, vigenza=None):
        return self.xml, vigenza or "20260101"


def _akn_piccolo(attach):
    return (
        '<akomaNtoso xmlns="%s"><act><meta><identification><FRBRWork><FRBRdate date="1900-01-01" name="x"/></FRBRWork>'
        '<FRBRExpression><FRBRdate date="2026-01-01" name="x"/></FRBRExpression></identification></meta>'
        "<body/><attachments>%s</attachments></act></akomaNtoso>" % (A, attach)
    ).encode("utf-8")


def _leggi_intero(monkeypatch, tmp_path, attach, extra=None):
    atto = {
        "id": ATTO,
        "sorgente": "akn",
        "profilo_ricerca": "attachment_articolo",
        "estremi": {"tipo": "rd", "numero": "1", "anno": "1900", "data": "1900-01-01", "titolo": "Atto di prova"},
    }
    atto.update(extra or {})
    fonte = _Fonte(_akn_piccolo(attach), tmp_path)
    monkeypatch.setattr(lettori, "atto_da_registro", lambda i: dict(atto))
    monkeypatch.setattr(akn, "Fonte", lambda rete=False: fonte)
    return lettori.leggi_atto({"id": ATTO})


def _articoli(doc):
    return {f["num"]: f for a in doc["allegati"] for f in a["figli"] if f["tipo"] == "articolo"}


def test_lettura_intera_di_un_akn_il_solo_segnaposto_e_abrogato_il_testo_vero_no(monkeypatch, tmp_path):
    doc = _leggi_intero(
        monkeypatch,
        tmp_path,
        _attachments(
            ("Regolamento-art. 1", "Regolamento-art. 1 " + SEG),
            ("Regolamento-art. 2", "Regolamento-art. 2. Il testo vero dell'articolo."),
            ("Regolamento-art. 3", "Regolamento-art. 3. " + SEG + " Visto, d'ordine."),
        ),
    )
    art = _articoli(doc)
    assert art["1"]["vigenza"]["stato"] == "abrogato" and art["1"]["vigenza"]["abrogato_da"] == "rd-1938-1009"
    assert art["1"]["vigenza"]["data_abrogazione"] is None
    assert art["2"]["vigenza"]["stato"] == "vigente" and art["3"]["vigenza"]["stato"] == "vigente"
    traccia = doc["_interno"]["articoli_annesso_abrogati"]
    assert list(traccia) == [art["1"]["id"]]
    assert traccia[art["1"]["id"]]["origine"] == "segnaposto_nella_fonte"
    assert doc["_interno"]["annessi_solo_segnaposto"].keys() == {art["1"]["id"]}


def test_lettura_intera_senza_il_profilo_la_regola_non_agisce(monkeypatch, tmp_path):
    doc = _leggi_intero(
        monkeypatch,
        tmp_path,
        _attachments(("Regolamento-art. 1", "Regolamento-art. 1 " + SEG)),
        extra={"profilo_ricerca": None},
    )
    assert "annessi_solo_segnaposto" not in doc["_interno"] and "articoli_annesso_abrogati" not in doc["_interno"]


def test_lettura_grezza_non_applica_la_regola(monkeypatch, tmp_path):
    atto = {
        "id": ATTO,
        "sorgente": "akn",
        "profilo_ricerca": "attachment_articolo",
        "estremi": {"tipo": "rd", "numero": "1", "anno": "1900", "data": "1900-01-01", "titolo": "Atto di prova"},
    }
    fonte = _Fonte(_akn_piccolo(_attachments(("Regolamento-art. 1", "Regolamento-art. 1 " + SEG))), tmp_path)
    doc = akn.LettoreAKN(atto, fonte, grezzo=True).leggi()
    art = _articoli(doc)
    assert art["1"]["vigenza"]["stato"] == "vigente"
    assert "articoli_annesso_abrogati" not in doc["_interno"]


def _doc_abrogato_dall_atto():
    atto = {
        "stato": "abrogato",
        "data_testo": "1900-01-01",
        "abrogato_da": "legge-2025-56",
        "data_abrogazione": "2025-05-09",
    }
    aid = "%s/all-1/art-1" % ATTO
    art = {
        "id": aid,
        "tipo": "articolo",
        "num": "1",
        "vigenza": {"stato": "vigente", "data_testo": None, "abrogato_da": None},
        "figli": [{"id": aid + "/par-1", "tipo": "paragrafo", "num": "1", "testo": "Testo", "figli": []}],
    }
    cont = {"id": ATTO + "/all-1", "tipo": "allegato", "num": "1", "figli": [art]}
    d = {
        "id": ATTO,
        "tipo_documento": "atto",
        "vigenza": dict(atto),
        "partizioni": [],
        "allegati": [cont],
        "_interno": {
            "dubbi": [],
            "profilo_ricerca": "attachment_articolo",
            "annessi_solo_segnaposto": {aid: {"abrogato_da": "rd-1938-1009", "residuo": SEG}},
        },
    }
    return d, art, atto


def test_regole_dopo_la_lettura_applica_a3_e_poi_la_regola_n2():
    d, art, atto = _doc_abrogato_dall_atto()
    cambi = lettori.regole_dopo_la_lettura(d)
    assert [c["id"] for c in cambi] == [art["id"]]
    assert d["_interno"]["articoli_annesso_abrogati"][art["id"]]["vigenza_prima"]["stato"] == "abrogato"
    assert art["vigenza"]["stato"] == "abrogato" and art["vigenza"]["abrogato_da"] == "rd-1938-1009"
    assert d["vigenza"] == atto
