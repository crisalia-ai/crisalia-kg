"""Tests for `parser.vigenza`, `parser.config`."""

from test_vigenza import XML_ABROGANTE, _ab, _doc, _FonteFinta

from parser import vigenza
from parser.config import carica

_INTERNO = {}


def _applica(atto, data, da, pid="legge-1973-366/art-1"):
    v, interno = _ab(data, da), _INTERNO
    interno.setdefault("dubbi", [])
    interno["dubbi"] = []
    v["data_testo"] = "2022-06-30"
    vigenza._decorrenza_dichiarata(atto, v, pid, interno)
    return v, interno


def test_la_voce_esiste_in_configurazione_una_sola_per_il_366():
    voci = carica()["vigenza"]["decorrenze_dichiarate"]
    assert [v["atto"] for v in voci] == ["legge-1973-366"]
    v = voci[0]
    assert (v["abrogato_da"], v["data_letta"], v["data"]) == ("dlgs-2021-36", "2022-07-01", "2023-07-01")
    for frase in (
        "073U0366_20220701.xml",
        "073U0366_20220703.xml",
        "073U0366_20220718.xml",
        "073U0366_20221115.xml",
        "prorogata dal 1° gennaio 2023 al 1° luglio 2023",
        "dal 1° luglio 2023 sono abrogati",
    ):
        assert frase in v["prova"], frase


def test_la_voce_sposta_la_partizione_a_2023_07_01_e_lascia_il_dubbio():
    v, interno = _applica("legge-1973-366", "2022-07-01", "dlgs-2021-36")
    assert v["data_abrogazione"] == "2023-07-01" and v["abrogato_da"] == "dlgs-2021-36"
    assert v["data_testo"] == "2022-06-30"
    (d,) = interno["dubbi"]
    assert "configs vigenza.decorrenze_dichiarate" in d["cosa"] and "motivo:" in d["cosa"] and "prova:" in d["cosa"]
    assert "2022-06-30" in d["cosa"]


def test_l_atto_legge_la_data_corretta_dalle_partizioni():
    _INTERNO.clear()
    parti = [_applica("legge-1973-366", "2022-07-01", "dlgs-2021-36")[0] for _ in range(3)]
    d = _doc(*parti)
    d["_interno"]["decorrenze_dichiarate_applicate"] = dict(_INTERNO["decorrenze_dichiarate_applicate"])
    s = vigenza.stato_atto(d, _FonteFinta(XML_ABROGANTE))
    assert s["data_abrogazione"] == "2023-07-01" and s["abrogato_da"] == "dlgs-2021-36"
    assert s["data_testo"] == "2022-06-30"
    assert "data_abrogazione_parziale" not in s


def test_con_data_letta_diversa_non_cambia_niente_e_resta_un_dubbio():
    v, interno = _applica("legge-1973-366", "2022-08-01", "dlgs-2021-36")
    assert v["data_abrogazione"] == "2022-08-01"
    assert len(interno["dubbi"]) == 1 and "non applicata" in interno["dubbi"][0]["cosa"]


def test_l_art_5_resta_al_2004_01_13():
    v, interno = _applica("legge-1973-366", "2004-01-13", "dpr-2003-357", "legge-1973-366/art-5")
    assert v["data_abrogazione"] == "2004-01-13" and v["abrogato_da"] == "dpr-2003-357"
    assert "non applicata" in interno["dubbi"][0]["cosa"]


def test_un_altro_atto_non_cambia_e_nessun_dubbio():
    v, interno = _applica("legge-1981-91", "2022-07-01", "dlgs-2021-36", "legge-1981-91/art-1")
    assert v["data_abrogazione"] == "2022-07-01" and interno["dubbi"] == []
