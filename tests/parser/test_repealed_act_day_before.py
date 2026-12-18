"""Tests for `parser.vigenza`, `parser.completezza_grezza`."""

from parser.vigenza import espressione_del_giorno_prima


class _V:
    def __init__(self, data, sha):
        self.data_espressione, self.sha256 = data, sha


class _Lettore:
    def __init__(self, versioni):
        self.versioni, self.chieste = versioni, []

    def versione(self, v):
        self.chieste.append(v)
        return self.versioni[v]


def _doc(stato, abrogazione, espressione):
    return {
        "vigenza": {"stato": stato, "data_abrogazione": abrogazione} if stato else None,
        "sorgente": {"data_espressione": espressione, "sha256": "ultima" * 10},
        "_interno": {"dubbi": []},
    }


def test_ultima_espressione_posteriore_all_abrogazione_si_legge_il_giorno_prima():
    doc = _doc("abrogato", "2001-04-27", "2001-12-20")
    lettore = _Lettore({"20010426": _V("2001-03-01", "prima" * 12)})
    espressione_del_giorno_prima(doc, None, lettore)
    assert lettore.chieste == ["20010426"]
    assert doc["sorgente"]["data_espressione"] == "2001-03-01"
    assert doc["sorgente"]["sha256"] == "prima" * 12
    assert "regola D3 ristretta" in doc["_interno"]["dubbi"][0]["cosa"]


def test_espressione_uguale_alla_data_di_abrogazione_resta():
    doc = _doc("abrogato", "2008-05-15", "2008-05-15")
    lettore = _Lettore({})
    espressione_del_giorno_prima(doc, None, lettore)
    assert lettore.chieste == []
    assert doc["sorgente"]["data_espressione"] == "2008-05-15"
    assert doc["_interno"]["dubbi"] == []


def test_espressione_precedente_all_abrogazione_resta():
    doc = _doc("abrogato", "2008-05-15", "2008-04-30")
    lettore = _Lettore({})
    espressione_del_giorno_prima(doc, None, lettore)
    assert lettore.chieste == [] and doc["sorgente"]["data_espressione"] == "2008-04-30"


def test_atto_non_abrogato_o_senza_data_non_cambia():
    for doc in (_doc(None, None, "2026-10-22"), _doc("abrogato", None, "2026-10-22")):
        lettore = _Lettore({})
        espressione_del_giorno_prima(doc, None, lettore)
        assert lettore.chieste == [] and doc["sorgente"]["data_espressione"] == "2026-10-22"


def test_il_controllo_di_completezza_parte_dall_ultima_espressione():
    from parser.completezza_grezza import sha_primaria

    sorgente = {"sha256": "giorno-prima"}
    assert sha_primaria(sorgente, {}) == "giorno-prima"
    assert sha_primaria(sorgente, {"espressione_ultima": {"sha256": "ultima"}}) == "ultima"


def test_la_sorgente_ricorda_l_ultima_espressione():
    doc = _doc("abrogato", "2004-01-01", "2006-01-01")
    lettore = _Lettore({"20031231": _V("2002-02-01", "p" * 64)})
    espressione_del_giorno_prima(doc, None, lettore)
    assert doc["_interno"]["espressione_ultima"] == {"data_espressione": "2006-01-01", "sha256": "ultima" * 10}
