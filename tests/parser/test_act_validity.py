"""Tests for `parser.vigenza`."""

from test_vigenza import XML_ABROGANTE, _ab, _doc, _FonteFinta

from parser import vigenza


def _atto(*vig):
    d = _doc(*vig)
    return vigenza.stato_atto(d, _FonteFinta(XML_ABROGANTE)), d


def test_368_atto_all_ultima_data_e_parte_principale_alla_prima():
    v, d = _atto(*([_ab("2015-06-25", "dlgs-2015-81")] * 3 + [_ab("2017-01-01", "dlgs-2015-81")]))
    assert v["data_abrogazione"] == "2017-01-01" and v["data_testo"] == "2016-12-31"
    assert v["abrogato_da"] == "dlgs-2015-81"
    assert v["data_abrogazione_parziale"] == "2015-06-25" and v["abrogato_parzialmente_da"] == "dlgs-2015-81"
    assert any("abrogazione parziale" in x["cosa"] for x in d["_interno"]["dubbi"])


def test_data_unica_nessun_campo_parziale():
    v, _ = _atto(_ab("2008-05-15", "dlgs-2008-81"), _ab("2008-05-15", "dlgs-2008-81"))
    assert v["data_abrogazione"] == "2008-05-15"
    assert "data_abrogazione_parziale" not in v and "abrogato_parzialmente_da" not in v


def test_abrogazione_precedente_di_un_altro_atto_anche_piu_numerosa_nessun_campo():
    v, _ = _atto(*([_ab("2000-04-22", "dlgs-2000-81")] * 18 + [_ab("2015-09-24", "dlgs-2015-150")] * 8))
    assert v["data_abrogazione"] == "2015-09-24" and v["abrogato_da"] == "dlgs-2015-150"
    assert "data_abrogazione_parziale" not in v and "abrogato_parzialmente_da" not in v


def test_stesso_abrogante_con_piu_date_vale_la_minima():
    v, _ = _atto(
        _ab("2016-03-03", "dlgs-2015-81"),
        _ab("2015-06-25", "dlgs-2015-81"),
        _ab("2017-01-01", "dlgs-2015-81"),
        _ab("2014-01-01", "dl-2013-9"),
    )
    assert v["data_abrogazione"] == "2017-01-01"
    assert v["data_abrogazione_parziale"] == "2015-06-25" and v["abrogato_parzialmente_da"] == "dlgs-2015-81"


def test_senza_abrogante_unico_nessun_campo_parziale():
    v, _ = _atto(_ab("2015-06-25", "dlgs-2015-81"), _ab("2017-01-01", "dlgs-2016-9"), _ab("2017-01-01", "dlgs-2016-10"))
    assert v["abrogato_da"] is None and v["data_abrogazione"] == "2017-01-01"
    assert "data_abrogazione_parziale" not in v


def test_abrogante_dell_ultima_data_con_una_data_precedente_propria():
    v, _ = _atto(_ab("2015-06-25", "dlgs-2015-81"), _ab("2017-01-01", "dlgs-2016-9"), _ab("2018-02-02", "dlgs-2016-9"))
    assert v["data_abrogazione"] == "2018-02-02" and v["abrogato_da"] == "dlgs-2016-9"
    assert v["data_abrogazione_parziale"] == "2017-01-01"


class _V:
    def __init__(self, data, sha):
        self.data_espressione, self.sha256 = data, sha


class _Lettore:
    def __init__(self):
        self.chieste = []

    def versione(self, v):
        self.chieste.append(v)
        return _V("2015-06-01", "prima" * 12)


def _doc_d3(abrogazione, espressione):
    return {
        "vigenza": {"stato": "abrogato", "data_abrogazione": abrogazione},
        "sorgente": {"data_espressione": espressione, "sha256": "ultima" * 10},
        "_interno": {"dubbi": []},
    }


def test_d3_come_prima_scatta_se_l_espressione_supera_l_abrogazione():
    doc = _doc_d3("2001-04-27", "2001-12-20")
    lettore = _Lettore()
    vigenza.espressione_del_giorno_prima(doc, None, lettore)
    assert lettore.chieste == ["20010426"] and doc["sorgente"]["data_espressione"] == "2015-06-01"


def test_d3_non_scatta_se_l_espressione_ha_la_data_dell_abrogazione():
    doc = _doc_d3("2017-01-01", "2017-01-01")
    lettore = _Lettore()
    vigenza.espressione_del_giorno_prima(doc, None, lettore)
    assert lettore.chieste == [] and doc["sorgente"]["data_espressione"] == "2017-01-01"


def test_la_regola_dell_atto_non_tocca_la_vigenza_delle_partizioni():
    d = _doc(_ab("2015-06-25", "dlgs-2015-81"), _ab("2017-01-01", "dlgs-2015-81"))
    vigenza.stato_atto(d, _FonteFinta(XML_ABROGANTE))
    assert [p["vigenza"]["data_abrogazione"] for p in d["partizioni"]] == ["2015-06-25", "2017-01-01"]
