"""Tests for `ricerca_normattiva.annessi_data`, `ricerca_normattiva.config_allegati`,
`ricerca_normattiva.grafo_esporta` and other modules.
"""

import argparse
import collections
import copy
import csv
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import pytest

from ricerca_normattiva import annessi_data as AD
from ricerca_normattiva import config_allegati as _CFG
from ricerca_normattiva import grafo_esporta as GE
from ricerca_normattiva import storicizza as S


@pytest.fixture(autouse=True)
def _d5_accesa(monkeypatch):
    orig = _CFG.carica

    def acc(path=None):
        c = orig(path)
        c["date_annessi"]["regola_d5"] = True
        return c

    monkeypatch.setattr(_CFG, "carica", acc)


ATTO = "legge-2000-1"
C = ATTO + "/all-1"
A1, A2 = C + "/art-1", C + "/art-2"


def _q(tipo, num, testo, vig=None, padre=ATTO):
    return [tipo, num, None, None, testo, None, vig, padre]


def _abr(data="2010-01-01", ab="legge-2009-5"):
    return {"stato": "abrogato", "data_testo": None, "abrogato_da": ab, "data_abrogazione": data}


def _eredita(art, v):
    return dict(v, ereditata_da=art) if v else v


def _scrivi(tmp_path, versioni, espressione="2000-01-05"):
    L = tmp_path / "lavoro" / "PLE_2000_000U0001"
    (L / "stor").mkdir(parents=True)
    (L / "akn").mkdir()
    (L / "registro.yaml").write_text(
        json.dumps({"atti": [{"estremi": {"tipo": "legge", "data": "2000-01-01", "numero": "1"}}]})
    )
    ver = []
    for j, (ini, R, parts, aa, *senza) in enumerate(versioni):
        ver.append({"V": j, "inizio": ini, "R": R})
        rec = {
            "j": j,
            "V": j,
            "inizio": S.iso(ini),
            "R": S.iso(R),
            "data_espressione": espressione,
            "partizioni": parts,
            "vigenza_atto": None,
            "ref": [],
            "ins": {},
        }
        if aa:
            rec["articoli_annesso_abrogati"] = aa
        if senza:
            rec["annesso_senza_regola"] = senza[0]
        with gzip.open(L / "stor" / ("V%d.json.gz" % j), "wt", encoding="utf-8") as f:
            json.dump(rec, f)
    (L / "akn" / ("000U0001_%s.xml" % versioni[-1][1])).write_bytes(b"<akomaNtoso/>")
    return {"L": str(L), "D": str(tmp_path), "id": ATTO, "codice": "000U0001", "ver": ver}


def _testo_abrogato(art, ab="legge-2009-5", data="2010-01-01"):
    v = _abr(data, ab)
    return {
        art: _q("articolo", "1", None, v, C),
        art + "/par-1": _q("paragrafo", "1", "Regolamento-art. 1", _eredita(art, v), art),
        art + "/par-2": _q("paragrafo", "2", "Art. 1.", v, art),
        art + "/par-3": _q("paragrafo", "3", "Testo dell'articolo", v, art),
    }


def _versioni(extra=None):
    v0 = {
        C: _q("allegato", "1", None, None, ATTO),
        A1: _q("articolo", "1", None, None, C),
        A1 + "/par-1": _q("paragrafo", "1", "Regolamento relativo", None, A1),
        A1 + "/par-2": _q("paragrafo", "2", "Art. 1.", None, A1),
        A1 + "/par-3": _q("paragrafo", "3", "Testo dell'articolo", None, A1),
        A2: _q("articolo", "2", None, None, C),
        A2 + "/par-1": _q("paragrafo", "1", "Regolamento-art. 2", None, A2),
        A2 + "/par-2": _q("paragrafo", "2", "Il Ministro designa i funzionari.", None, A2),
    }
    v1 = {k: copy.deepcopy(x) for k, x in v0.items() if not k.startswith(A1)}
    v1.update(_testo_abrogato(A1, **(extra or {})))
    return [
        (None, "20091231", v0, None),
        ("20100101", "20191231", v1, [A1]),
        ("20200101", "20261031", copy.deepcopy(v1), [A1]),
    ]


def _storico(tmp_path, **kw):
    ctx = _scrivi(tmp_path, _versioni(kw or None))
    return S.storicizza_atto({}, ctx)


def _iv(st, pid):
    return [(i["dal"], i["al"], i["stato"]) for i in st["partizioni"][pid]["intervalli"]]


def test_storicizza_flag_e_elenco_degli_articoli_abrogati(tmp_path):
    st = _storico(tmp_path)
    assert st["annessi_abrogati"] == [A1]
    assert st["anomalie"] == []
    iv = st["partizioni"][A1]["intervalli"]
    assert [(i["dal"], i["al"], i["stato"]) for i in iv] == [
        ("2000-01-05", "2009-12-31", "vigente"),
        ("2010-01-01", None, "abrogato"),
    ]
    assert "abrogato_annesso" in iv[1]["flag"] and "abrogato_annesso" not in iv[0]["flag"]
    assert iv[1]["versioni"] == [1, 2] and iv[1]["vigenza_parser"]["abrogato_da"] == "legge-2009-5"
    assert _iv(st, A1 + "/par-1")[-1] == ("2010-01-01", None, "abrogato")
    assert st["partizioni"][A1 + "/par-1"]["intervalli"][-1]["vigenza_parser"]["ereditata_da"] == A1
    assert (
        _iv(st, A2) == [("2000-01-05", None, "vigente")]
        and "annessi_abrogati" in st
        and A2 not in st["annessi_abrogati"]
    )


def test_senza_articoli_annesso_lo_storico_non_cambia_salvo_la_lista_vuota(tmp_path):
    v = [(None, "20261031", {A2: _q("articolo", "2", "t", None, C)}, None)]
    st = S.storicizza_atto({}, _scrivi(tmp_path, v))
    assert st["annessi_abrogati"] == []
    assert all("abrogato_annesso" not in i["flag"] for P in st["partizioni"].values() for i in P["intervalli"])


def test_data_uguale_all_entrata_in_vigore_dell_abrogante(tmp_path):
    st = _storico(tmp_path)
    cont, righe = AD.risolvi_date_annessi([st], {"legge-2009-5": "2010-01-01"})
    iv = st["partizioni"][A1]["intervalli"]
    assert [(i["dal"], i["al"]) for i in iv] == [("2000-01-05", "2009-12-31"), ("2010-01-01", None)]
    assert "data_da_abrogante" in iv[1]["flag"] and "data_da_versione" not in iv[1]["flag"]
    assert righe[0]["esito"] == "uguale" and righe[0]["fonte_data"] == "entrata_in_vigore_abrogante"


def test_abrogante_prima_della_versione_di_meno_di_un_anno_non_sposta_efficacia_differita(tmp_path):
    st = _storico(tmp_path)
    cont, righe = AD.risolvi_date_annessi([st], {"legge-2009-5": "2009-06-01"})
    assert _iv(st, A1) == [("2000-01-05", "2009-12-31", "vigente"), ("2010-01-01", None, "abrogato")]
    assert (
        righe[0]["fonte_data"] == "efficacia_differita"
        and righe[0]["dal_dopo"] == "2010-01-01"
        and righe[0]["figli_spostati"] == 0
    )
    assert "efficacia_differita" in st["partizioni"][A1]["intervalli"][-1]["flag"]


def test_abrogante_prima_della_versione_di_un_anno_o_piu_sposta_l_articolo_e_i_figli_ereditati(tmp_path):
    st = _storico(tmp_path)
    cont, righe = AD.risolvi_date_annessi([st], {"legge-2009-5": "2009-01-01"})
    assert _iv(st, A1) == [("2000-01-05", "2008-12-31", "vigente"), ("2009-01-01", None, "abrogato")]
    assert _iv(st, A1 + "/par-1") == [("2000-01-05", "2008-12-31", "vigente"), ("2009-01-01", None, "abrogato")]
    assert _iv(st, A1 + "/par-2")[-1] == ("2010-01-01", None, "abrogato")
    assert (
        righe[0]["figli_spostati"] == 1
        and righe[0]["dal_prima"] == "2010-01-01"
        and righe[0]["dal_dopo"] == "2009-01-01"
    )
    fl = st["partizioni"][A1]["intervalli"][-1]["flag"]
    assert "data_da_abrogante" in fl and "versione_tardiva" in fl and "data_incerta" in fl
    assert cont["data_spostata"] == 1


def test_abrogante_dopo_la_versione_allunga_l_intervallo_vigente(tmp_path):
    st = _storico(tmp_path)
    AD.risolvi_date_annessi([st], {"legge-2009-5": "2010-03-01"})
    assert _iv(st, A1) == [("2000-01-05", "2010-02-28", "vigente"), ("2010-03-01", None, "abrogato")]


def test_abrogante_non_nel_grafo_o_senza_entrata_in_vigore_data_da_versione(tmp_path):
    for eiv in ({}, {"legge-2009-5": None}):
        st = _storico(tmp_path / ("x%d" % len(eiv)))
        cont, righe = AD.risolvi_date_annessi([st], {k: v for k, v in eiv.items() if v})
        iv = st["partizioni"][A1]["intervalli"]
        assert [(i["dal"], i["al"]) for i in iv] == [("2000-01-05", "2009-12-31"), ("2010-01-01", None)]
        assert "data_da_versione" in iv[1]["flag"] and "data_da_abrogante" not in iv[1]["flag"]
        assert righe[0]["esito"] == "abrogante_senza_entrata_in_vigore" and righe[0]["fonte_data"] == "versione"


def test_abrogante_non_riconoscibile_data_da_versione(tmp_path):
    ctx = _scrivi(
        tmp_path,
        [
            (None, "20091231", {A1: _q("articolo", "1", "t", None, C)}, None),
            ("20100101", "20261031", _testo_abrogato(A1, ab=None), [A1]),
        ],
    )
    st = S.storicizza_atto({}, ctx)
    cont, righe = AD.risolvi_date_annessi([st], {"legge-2009-5": "2009-06-01"})
    assert righe[0]["esito"] == "abrogante_non_riconoscibile"
    assert (
        "data_da_versione" in st["partizioni"][A1]["intervalli"][-1]["flag"]
        and st["partizioni"][A1]["intervalli"][-1]["dal"] == "2010-01-01"
    )


def test_data_incoerente_con_gli_intervalli_resta_la_data_della_versione(tmp_path):
    st = _storico(tmp_path)
    AD.risolvi_date_annessi([st], {"legge-2009-5": "2000-01-05"})
    iv = st["partizioni"][A1]["intervalli"]
    assert [(i["dal"], i["al"]) for i in iv] == [("2000-01-05", "2009-12-31"), ("2010-01-01", None)]
    assert "data_da_versione" in iv[1]["flag"] and "data_abrogante_incoerente" in iv[1]["flag"]
    ctx = _scrivi(tmp_path / "b", [(None, "20261031", _testo_abrogato(A1), [A1])])
    st = S.storicizza_atto({}, ctx)
    cont, righe = AD.risolvi_date_annessi([st], {"legge-2009-5": "1999-01-01"})
    assert righe[0]["esito"] == "prima_dell_inizio" and st["partizioni"][A1]["intervalli"][0]["dal"] == "2000-01-05"


def test_articolo_con_testo_vero_e_atti_senza_la_regola_non_cambiano(tmp_path):
    st = _storico(tmp_path)
    prima = copy.deepcopy(st["partizioni"][A2])
    AD.risolvi_date_annessi([st], {"legge-2009-5": "2009-06-01"})
    assert st["partizioni"][A2] == prima
    vecchio = {
        "atto": "x-1-1",
        "partizioni": {
            "x-1-1/art-1": {"intervalli": [{"dal": "2000-01-01", "al": None, "stato": "abrogato", "flag": []}]}
        },
    }
    ref = copy.deepcopy(vecchio)
    assert AD.risolvi_date_annessi([vecchio], {}) == (collections.Counter(), []) and vecchio == ref


def test_eiv_solo_atti_letti_con_la_v0():
    s0 = {
        "atto": "a-1-1",
        "partizioni": {"a-1-1/art-1": {}},
        "versioni": [{"V": 0, "dal": "1938-08-05"}, {"V": 1, "dal": "1950-01-01"}],
    }
    s1 = {"atto": "a-1-2", "partizioni": {"x": {}}, "versioni": [{"V": 1, "dal": "1950-01-01"}]}
    s2 = {"atto": "a-1-3", "partizioni": {}, "versioni": [{"V": 0, "dal": "1938-08-05"}]}
    s3 = {"atto": "a-1-1", "partizioni": {"y": {}}, "versioni": [{"V": 0, "dal": "1999-01-01"}]}
    assert AD.eiv_da_storici([s0, s1, s2, s3]) == {"a-1-1": "1938-08-05"}


def test_esporta_applica_la_data_e_scrive_la_tabella(tmp_path):
    st = _storico(tmp_path / "w")
    eiv = tmp_path / "eiv.tsv"
    AD.scrivi_eiv({"legge-2009-5": "2009-01-01"}, str(eiv))
    out = tmp_path / "grafo" / "csv"
    GE.esporta(
        argparse.Namespace(storici=str(tmp_path / "w" / "storico"), out=str(out), src="", campione="", eiv=str(eiv))
    )
    righe = list(csv.DictReader(open(out / "nodi_intervallo.csv", encoding="utf-8")))
    a1 = [(r["dal:date"], r["al:date"], r["stato"], r["flag:string[]"]) for r in righe if r["partizione"] == A1]
    assert a1[0][:3] == ("2000-01-05", "2008-12-31", "vigente")
    assert (
        a1[1][:3] == ("2009-01-01", "", "abrogato")
        and "data_da_abrogante" in a1[1][3]
        and "abrogato_annesso" in a1[1][3]
    )
    tab = list(csv.DictReader(open(out / ".." / "ANNESSI_DATE.tsv", encoding="utf-8"), delimiter="\t"))
    assert [(r["partizione"], r["dal_prima"], r["dal_dopo"], r["esito"]) for r in tab] == [
        (A1, "2010-01-01", "2009-01-01", "spostata")
    ]
    man = json.load(open(out / "MANIFEST.json"))
    assert man["conteggi"]["ANNESSI_fonte:entrata_in_vigore_abrogante"] == 1


def test_esporta_senza_eiv_lo_calcola_dagli_storici(tmp_path):
    st = _storico(tmp_path / "w")
    ab = {
        "schema": S.VERSIONE_SCHEMA,
        "atto": "legge-2009-5",
        "id_parser": "legge-2009-5",
        "codice": "009U0005",
        "versioni": [{"V": 0, "dal": "2009-01-01", "al": None, "uscita": True}],
        "osservato_fino_al": "2026-10-31",
        "vigenza_atto": {},
        "vigenza_ricavata": None,
        "intervalli_atto": [{"dal": "2009-01-01", "al": None, "stato": "vigente"}],
        "partizioni": {
            "legge-2009-5/art-1": {
                "tipo": "articolo",
                "num": "1",
                "etichetta": None,
                "padre": "legge-2009-5",
                "intervalli": [
                    {
                        "dal": "2009-01-01",
                        "al": None,
                        "stato": "vigente",
                        "flag": [],
                        "impronta": "x",
                        "testo": [None, "t", None],
                        "vigenza_parser": None,
                        "versioni": [0],
                    }
                ],
            }
        },
        "eventi": [],
        "novelle": [],
        "modifiche_attive": [],
        "citazioni": [],
        "allegati_non_letti": {},
        "anomalie": [],
        "rossi": [],
        "verde": True,
    }
    d = tmp_path / "w" / "storico"
    with gzip.open(d / "PLE_2009_009U0005.json.gz", "wt", encoding="utf-8") as f:
        json.dump(ab, f)
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(d), out=str(out), src="", campione=""))
    righe = list(csv.DictReader(open(out / "nodi_intervallo.csv", encoding="utf-8")))
    a1 = [(r["dal:date"], r["stato"]) for r in righe if r["partizione"] == A1]
    assert a1 == [("2000-01-05", "vigente"), ("2009-01-01", "abrogato")]


def _vigente_come_v0():
    v0 = _versioni()[0][2]
    return {A1: {k: v for k, v in v0.items() if k.startswith(A1)}}


def test_la_regola_vale_solo_per_la_serie_finale_di_versioni(tmp_path):
    v = _versioni()
    v0 = v[0][2]
    ab = _testo_abrogato(A1)
    versioni = [
        (None, "20091231", v0, None),
        (
            "20100101",
            "20141231",
            {**{k: x for k, x in v0.items() if not k.startswith(A1)}, **ab},
            [A1],
            _vigente_come_v0(),
        ),
        ("20150101", "20261031", copy.deepcopy(v0), None),
    ]
    st = S.storicizza_atto({}, _scrivi(tmp_path, versioni))
    assert st["annessi_abrogati"] == []
    assert _iv(st, A1) == [("2000-01-05", None, "vigente")]
    assert all(
        i["stato"] == "vigente" for pid in (A1 + "/par-1", A1 + "/par-3") for i in st["partizioni"][pid]["intervalli"]
    )
    assert all("abrogato_annesso" not in i["flag"] for P in st["partizioni"].values() for i in P["intervalli"])


def test_serie_finale_dopo_una_serie_di_mezzo_conta_solo_la_finale(tmp_path):
    v0 = _versioni()[0][2]
    senza = _vigente_come_v0()
    ab = _testo_abrogato(A1)
    rest = {k: x for k, x in v0.items() if not k.startswith(A1)}
    versioni = [
        (None, "20091231", v0, None),
        ("20100101", "20121231", {**rest, **ab}, [A1], senza),
        ("20130101", "20151231", copy.deepcopy(v0), None),
        ("20160101", "20261031", {**copy.deepcopy(rest), **_testo_abrogato(A1, data="2016-01-01")}, [A1], senza),
    ]
    st = S.storicizza_atto({}, _scrivi(tmp_path, versioni))
    assert st["annessi_abrogati"] == [A1]
    assert _iv(st, A1) == [("2000-01-05", "2015-12-31", "vigente"), ("2016-01-01", None, "abrogato")]
