"""Tests for `parser.vigenza`, `parser.lettori`."""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from parser import vigenza
from parser.lettori import akn as modulo_akn

NS = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
XML_CON = '<akomaNtoso xmlns="%s"><act><preamble><p>Visto</p></preamble></act></akomaNtoso>' % NS
XML_SENZA = '<akomaNtoso xmlns="%s"><act><preamble><p/></preamble></act></akomaNtoso>' % NS


def _doc(vig_atto=None):
    art = {
        "id": "x/art-1",
        "tipo": "articolo",
        "num": "1",
        "figli": [],
        "vigenza": {"stato": "abrogato", "data_testo": None, "abrogato_da": "dlgs-2010-212", "data_abrogazione": None},
    }
    pre = {"id": "x/pre", "tipo": "preambolo", "num": None, "figli": []}
    d = {
        "id": "x",
        "estremi": {"tipo": "rd", "numero": 175, "anno": 1905, "data": "1905-04-02", "titolo": "T"},
        "sorgente": {"codice_redazionale": "005U0175", "vigenza_richiesta": "2026-10-31"},
        "partizioni": [pre, art],
        "allegati": [],
        "_interno": {"dubbi": []},
    }
    if vig_atto:
        d["vigenza"] = vig_atto
    return d


class _Fonte:
    def __init__(self, cartella):
        self.cartella = Path(cartella)

    def akn(self, atto_id):
        raise KeyError(atto_id)

    def file_akn(self, codice, v):
        return self.cartella / ("%s_%s.xml" % (codice, v))


def _cosa(d):
    return [x["cosa"] for x in d["_interno"]["dubbi"]]


def test_stato_atto_senza_data_lo_dichiara_e_non_la_inventa(tmp_path):
    d = _doc()
    v = vigenza.stato_atto(d, _Fonte(tmp_path))
    assert v["stato"] == "abrogato"
    assert v["data_abrogazione"] is None and v["data_testo"] is None
    assert v["abrogato_da"] == "dlgs-2010-212"
    assert any("NON DISPONIBILE" in c for c in _cosa(d))


def test_stato_atto_con_data_non_dichiara_la_mancanza(tmp_path):
    d = _doc()
    d["partizioni"][1]["vigenza"]["data_abrogazione"] = "2010-12-16"
    assert vigenza.stato_atto(d, _Fonte(tmp_path))["data_abrogazione"] == "2010-12-16"
    assert not any("NON DISPONIBILE" in c for c in _cosa(d))


def test_preambolo_senza_data_e_senza_versioni_si_toglie_con_un_dubbio(tmp_path):
    (tmp_path / "005U0175_20261031.xml").write_text(XML_SENZA, encoding="utf-8")
    (tmp_path / "005U0175_20101215.xml").write_text(XML_SENZA, encoding="utf-8")
    d = _doc()
    d["vigenza"] = vigenza.stato_atto(d, _Fonte(tmp_path))
    vigenza.preambolo_alla_data(d, _Fonte(tmp_path), SimpleNamespace(atto={"id": "x"}))
    assert [n["id"] for n in d["partizioni"]] == ["x/art-1"]
    assert d["vigenza"]["data_abrogazione"] is None and d["vigenza"]["data_testo"] is None
    assert any("preambolo vuoto e nessuna versione" in c for c in _cosa(d))


def _finta_lettura(monkeypatch, lette):
    class Finto:
        def __init__(self, atto, fonte, vigenza=None, grezzo=False):
            lette.append(vigenza)

        def leggi(self):
            pre = {
                "id": "x/pre",
                "tipo": "preambolo",
                "num": None,
                "figli": [{"id": "x/pre/par-1", "tipo": "paragrafo", "num": None, "figli": [], "testo": "Visto"}],
            }
            return {"partizioni": [pre], "_interno": {"provenienza": {"x/pre": "prov"}, "testo_fonte": {"x/pre": {}}}}

    monkeypatch.setattr(modulo_akn, "LettoreAKN", Finto)
    monkeypatch.setattr(vigenza, "_registro_del_giorno_prima", lambda *a, **k: None)
    monkeypatch.setattr(vigenza, "registri_della_partizione", lambda *a, **k: {})
    monkeypatch.setattr(vigenza, "registra_altra_fonte", lambda *a, **k: None)
    monkeypatch.setattr(vigenza, "nel_file", lambda p: p)


def test_preambolo_senza_data_viene_dalla_versione_piu_recente_che_lo_ha(tmp_path, monkeypatch):
    (tmp_path / "005U0175_19000101.xml").write_text(XML_CON, encoding="utf-8")
    (tmp_path / "005U0175_20101215.xml").write_text(XML_CON, encoding="utf-8")
    (tmp_path / "005U0175_20261031.xml").write_text(XML_SENZA, encoding="utf-8")
    d = _doc()
    d["vigenza"] = vigenza.stato_atto(d, _Fonte(tmp_path))
    lette = []
    _finta_lettura(monkeypatch, lette)
    vigenza.preambolo_alla_data(d, _Fonte(tmp_path), SimpleNamespace(atto={"id": "x"}))
    assert lette == ["20101215"]
    assert d["partizioni"][0]["figli"][0]["testo"] == "Visto"
    assert d["vigenza"]["data_abrogazione"] is None and d["vigenza"]["data_testo"] is None
    assert d["_interno"]["sostituzioni"][0]["versione_prec"] == "20101215"
    assert any("la più recente in cache" in c for c in _cosa(d))
    assert not any("giorno prima dell'abrogazione" in c for c in _cosa(d))


def test_preambolo_con_data_usa_ancora_il_giorno_prima(tmp_path, monkeypatch):
    d = _doc({"stato": "abrogato", "data_testo": "2010-12-15", "abrogato_da": "y", "data_abrogazione": "2010-12-16"})
    lette = []
    _finta_lettura(monkeypatch, lette)
    vigenza.preambolo_alla_data(d, _Fonte(tmp_path), SimpleNamespace(atto={"id": "x"}))
    assert lette == ["20101215"]
    assert any("giorno prima dell'abrogazione" in c for c in _cosa(d))
