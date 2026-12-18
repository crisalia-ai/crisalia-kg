"""Tests for `ricerca_normattiva.annessi_data`, `ricerca_normattiva.config_allegati`, `ricerca_normattiva.storicizza`
and other modules.
"""

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import gzip
import json

import pytest

from ricerca_normattiva import annessi_data as AD
from ricerca_normattiva import config_allegati as CFG
from ricerca_normattiva import storicizza as S


@pytest.fixture(autouse=True)
def _d5_accesa(monkeypatch):
    orig = CFG.carica

    def acc(path=None):
        c = orig(path)
        c["date_annessi"]["regola_d5"] = True
        return c

    monkeypatch.setattr(CFG, "carica", acc)


ATTO = "legge-2000-1"
A1 = ATTO + "/all-1/art-1"
OSS = "2026-10-31"


def _storico(dal_vi, ab="legge-2009-5", prec_dal="2000-01-05", dal_iv=None, **det):
    dal_iv = dal_iv or dal_vi
    prec_al = AD.giorno_prima(dal_iv)
    d = {"abrogato_da": ab, "dal": dal_vi, "V": 3, "come_modificato": False, "serie_romana": False}
    d.update(det)
    return {
        "atto": ATTO,
        "osservato_fino_al": OSS,
        "annessi_abrogati": [A1],
        "annessi_dettaglio": {A1: d},
        "partizioni": {
            A1: {
                "tipo": "articolo",
                "intervalli": [
                    {"dal": prec_dal, "al": prec_al, "stato": "vigente", "flag": [], "vigenza_parser": None},
                    {
                        "dal": dal_iv,
                        "al": None,
                        "stato": "abrogato",
                        "flag": ["abrogato_annesso"],
                        "vigenza_parser": {"abrogato_da": ab},
                    },
                ],
            }
        },
    }


def _applica(s, eiv):
    cont, righe = AD.risolvi_date_annessi([s], eiv)
    assert len(righe) == 1
    return cont, righe[0], s["partizioni"][A1]["intervalli"]


def test_eiv_non_anteriore_alla_versione_vale_l_eiv_e_l_articolo_resta_vigente_fino_ad_allora():
    s = _storico("2010-01-01", "legge-2009-5")
    cont, r, iv = _applica(s, {"legge-2009-5": "2012-03-01"})
    assert (r["fonte_data"], r["flag"], r["dal_dopo"]) == ("entrata_in_vigore_abrogante", "", "2012-03-01")
    assert [(i["dal"], i["al"], i["stato"]) for i in iv] == [
        ("2000-01-05", "2012-02-29", "vigente"),
        ("2012-03-01", None, "abrogato"),
    ]
    assert "data_da_abrogante" in iv[1]["flag"] and "data_incerta" not in iv[1]["flag"]


def test_eiv_anteriore_alla_versione_di_meno_di_un_anno_e_efficacia_differita():
    s = _storico("2010-01-01", "legge-2009-5")
    cont, r, iv = _applica(s, {"legge-2009-5": "2009-06-01"})
    assert (r["fonte_data"], r["flag"], r["dal_dopo"]) == ("efficacia_differita", "", "2010-01-01")
    assert (
        iv[1]["dal"] == "2010-01-01" and "efficacia_differita" in iv[1]["flag"] and "data_incerta" not in iv[1]["flag"]
    )


def test_come_modificato_vale_la_data_della_versione_e_la_data_e_incerta():
    s = _storico("2010-01-01", "legge-1900-5", come_modificato=True)
    cont, r, iv = _applica(s, {"legge-1900-5": "1900-02-02"})
    assert (r["fonte_data"], r["flag"], r["dal_dopo"]) == ("efficacia_differita", "come_modificato", "2010-01-01")
    assert "come_modificato" in iv[1]["flag"] and "data_incerta" in iv[1]["flag"]


def test_versione_tardiva_vale_l_eiv_se_la_distanza_e_la_soglia_o_piu():
    soglia = CFG.carica()["date_annessi"]["soglia_versione_tardiva_giorni"]
    assert soglia == 365
    assert AD.data_dell_abrogazione("2010-01-01", "2009-01-01", False, soglia) == (
        "2009-01-01",
        "entrata_in_vigore_abrogante",
        "versione_tardiva",
    )
    assert AD.data_dell_abrogazione("2010-01-01", "2009-01-02", False, soglia) == (
        "2010-01-01",
        "efficacia_differita",
        "",
    )
    assert AD.data_dell_abrogazione("2010-01-01", "2009-01-02", False, 364)[2] == "versione_tardiva"
    s = _storico("1985-06-01", "rd-1895-5", prec_dal="1886-01-01")
    cont, r, iv = _applica(s, {"rd-1895-5": "1895-01-30"})
    assert (r["fonte_data"], r["flag"], r["dal_dopo"]) == (
        "entrata_in_vigore_abrogante",
        "versione_tardiva",
        "1895-01-30",
    )
    assert [(i["dal"], i["al"]) for i in iv] == [("1886-01-01", "1895-01-29"), ("1895-01-30", None)]
    assert "versione_tardiva" in iv[1]["flag"] and "data_incerta" in iv[1]["flag"]


def test_abrogante_non_riconoscibile_o_a_numero_romano_data_dalla_versione():
    s = _storico("1990-01-01", None, serie_romana=True)
    cont, r, iv = _applica(s, {})
    assert (r["fonte_data"], r["dal_dopo"], r["esito"]) == ("versione", "1990-01-01", "abrogante_serie_romana")
    assert (
        "abrogante_serie_romana" in iv[1]["flag"]
        and "data_incerta" in iv[1]["flag"]
        and "data_da_versione" in iv[1]["flag"]
    )
    s2 = _storico("1990-01-01", None)
    cont, r2, iv2 = _applica(s2, {})
    assert r2["esito"] == "abrogante_non_riconoscibile" and "data_incerta" not in iv2[1]["flag"]
    s3 = _storico("1990-01-01", "legge-1950-9")
    cont, r3, iv3 = _applica(s3, {})
    assert r3["esito"] == "abrogante_senza_entrata_in_vigore" and r3["dal_dopo"] == "1990-01-01"


def test_data_dopo_la_fine_dell_osservazione_e_futuro():
    s = _storico("2026-10-01", "dlgs-2025-123", dal_iv="2026-10-01")
    cont, r, iv = _applica(s, {"dlgs-2025-123": "2027-01-01"})
    assert r["dal_dopo"] == "2027-01-01" and r["futuro"] == 1 and "futuro" in iv[1]["flag"]
    assert cont["futuro"] == 1
    s2 = _storico("2027-01-01", None, dal_iv="2027-01-01")
    cont, r2, iv2 = _applica(s2, {})
    assert r2["futuro"] == 1 and "futuro" in iv2[1]["flag"]
    s3 = _storico("2020-01-01", "legge-2019-1")
    cont, r3, iv3 = _applica(s3, {"legge-2019-1": "2019-12-31"})
    assert r3["futuro"] == 0 and "futuro" not in iv3[1]["flag"]


def test_la_data_della_versione_vale_anche_se_l_intervallo_dello_storico_parte_da_un_altro_giorno():
    s = _storico("2010-01-01", None, dal_iv="2012-05-05")
    s["partizioni"][A1]["intervalli"][0]["al"] = "2012-05-04"
    cont, r, iv = _applica(s, {})
    assert r["dal_dopo"] == "2010-01-01" and r["dal_prima"] == "2012-05-05"
    assert [(i["dal"], i["al"]) for i in iv] == [("2000-01-05", "2009-12-31"), ("2010-01-01", None)]


def test_data_che_non_entra_fra_gli_intervalli_resta_quella_della_versione_marcata():
    s = _storico("2010-01-01", "legge-9-9")
    s["partizioni"][A1]["intervalli"].pop(0)
    cont, r, iv = _applica(s, {"legge-9-9": "1990-01-01"})
    assert r["fonte_data"] == "versione" and r["dal_dopo"] == "2010-01-01" and r["esito"] == "prima_dell_inizio"
    assert "data_abrogante_incoerente" in iv[0]["flag"] and "data_da_versione" in iv[0]["flag"]


def test_storico_senza_dettaglio_usa_l_abrogante_dello_storico_e_la_data_dell_intervallo():
    s = _storico("2010-01-01", "legge-2009-5")
    s.pop("annessi_dettaglio")
    cont, r, iv = _applica(s, {"legge-2009-5": "2012-03-01"})
    assert r["dal_dopo"] == "2012-03-01" and r["fonte_data"] == "entrata_in_vigore_abrogante"


def test_i_figli_ereditati_seguono_l_articolo_e_ne_prendono_i_flag():
    s = _storico("2010-01-01", "legge-2009-5")
    fig = A1 + "/par-1"
    s["partizioni"][fig] = {
        "tipo": "paragrafo",
        "intervalli": [
            {"dal": "2000-01-05", "al": "2009-12-31", "stato": "vigente", "flag": [], "vigenza_parser": None},
            {"dal": "2010-01-01", "al": None, "stato": "abrogato", "flag": [], "vigenza_parser": {"ereditata_da": A1}},
        ],
    }
    cont, r, iv = _applica(s, {"legge-2009-5": "2012-03-01"})
    f = s["partizioni"][fig]["intervalli"]
    assert [(i["dal"], i["al"]) for i in f] == [("2000-01-05", "2012-02-29"), ("2012-03-01", None)] and r[
        "figli_spostati"
    ] == 1
    assert "data_da_abrogante" in f[1]["flag"]


def _scrivi(tmp_path, versioni):
    L = tmp_path / "lavoro" / "PLE_2000_000U0001"
    (L / "stor").mkdir(parents=True)
    (L / "akn").mkdir()
    (L / "registro.yaml").write_text(
        json.dumps({"atti": [{"estremi": {"tipo": "legge", "data": "2000-01-01", "numero": "1"}}]})
    )
    ver = []
    for j, (ini, R, parts, aa, sg) in enumerate(versioni):
        ver.append({"V": j, "inizio": ini, "R": R})
        rec = {
            "j": j,
            "V": j,
            "inizio": S.iso(ini),
            "R": S.iso(R),
            "data_espressione": "2000-01-05",
            "partizioni": parts,
            "vigenza_atto": None,
            "ref": [],
            "ins": {},
        }
        if aa:
            rec["articoli_annesso_abrogati"] = aa
            rec["annessi_segnali"] = sg
        with gzip.open(L / "stor" / ("V%d.json.gz" % j), "wt", encoding="utf-8") as f:
            json.dump(rec, f)
    (L / "akn" / ("000U0001_%s.xml" % versioni[-1][1])).write_bytes(b"<akomaNtoso/>")
    return {"L": str(L), "D": str(tmp_path), "id": ATTO, "codice": "000U0001", "ver": ver}


def _q(tipo, num, testo, vig=None, padre=ATTO):
    return [tipo, num, None, None, testo, None, vig, padre]


def test_lo_storico_porta_la_prima_versione_della_serie_finale_e_i_segnali_di_quella(tmp_path):
    C = ATTO + "/all-1"
    abr = {"stato": "abrogato", "data_testo": None, "abrogato_da": "legge-2009-5", "data_abrogazione": None}
    v0 = {
        C: _q("allegato", "1", None, None, ATTO),
        A1: _q("articolo", "1", None, None, C),
        A1 + "/par-1": _q("paragrafo", "1", "Testo vero", None, A1),
    }
    vx = {
        C: _q("allegato", "1", None, None, ATTO),
        A1: _q("articolo", "1", None, abr, C),
        A1 + "/par-1": _q("paragrafo", "1", "((ARTICOLO ABROGATO))", abr, A1),
    }
    sg1 = {A1: {"abrogato_da": "legge-2009-5", "come_modificato": False, "serie_romana": False}}
    sg2 = {A1: {"abrogato_da": "legge-2011-7", "come_modificato": True, "serie_romana": False}}
    ctx = _scrivi(
        tmp_path,
        [
            (None, "20091231", v0, None, None),
            ("20100101", "20191231", copy.deepcopy(vx), [A1], sg1),
            ("20200101", "20261031", copy.deepcopy(vx), [A1], sg2),
        ],
    )
    st = S.storicizza_atto({}, ctx)
    assert st["annessi_abrogati"] == [A1]
    assert st["annessi_dettaglio"] == {
        A1: {
            "V": 1,
            "dal": "2010-01-01",
            "abrogato_da": "legge-2009-5",
            "come_modificato": False,
            "serie_romana": False,
            "da_segnaposto": False,
        }
    }
    v = [(None, "20261031", {C: _q("allegato", "1", None, None, ATTO)}, None, None)]
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as t:
        st2 = S.storicizza_atto({}, _scrivi(Path(t), v))
    assert st2["annessi_dettaglio"] == {} and st2["annessi_abrogati"] == []


def test_due_atti_con_lo_stesso_id_l_annesso_abrogato_segue_l_id_disambiguato(tmp_path):
    from ricerca_normattiva import grafo_esporta as GE

    s = _storico("2010-01-01", "legge-2009-5")
    s.update(
        id_parser=ATTO,
        codice="000U0002",
        versioni=[{"V": 0, "dal": "2000-01-05", "al": None, "uscita": True}],
        eventi=[],
        novelle=[],
        citazioni=[],
        allegati_non_letti={},
    )
    for P in s["partizioni"].values():
        P["padre"] = ATTO
    r = GE.rinomina(copy.deepcopy(s), ATTO + "~000U0002")
    pid = ATTO + "~000U0002/all-1/art-1"
    assert r["annessi_abrogati"] == [pid] and list(r["annessi_dettaglio"]) == [pid] and pid in r["partizioni"]
    cont, righe = AD.risolvi_date_annessi([r], {"legge-2009-5": "2012-03-01"})
    assert len(righe) == 1 and righe[0]["partizione"] == pid and righe[0]["dal_dopo"] == "2012-03-01"


def test_con_la_regola_d5_spenta_vale_la_data_della_fonte():
    spenta = CFG.carica()
    spenta["date_annessi"]["regola_d5"] = False
    s = _storico("2010-01-01", "legge-2009-5")
    cont, righe = AD.risolvi_date_annessi([s], {"legge-2009-5": "2012-03-01"}, spenta)
    iv = s["partizioni"][A1]["intervalli"]
    assert [(i["dal"], i["stato"]) for i in iv] == [("2000-01-05", "vigente"), ("2010-01-01", "abrogato")]
    assert (
        righe[0]["esito"] == "d5_spenta"
        and righe[0]["fonte_data"] == "versione"
        and righe[0]["dal_dopo"] == "2010-01-01"
    )
    assert (
        "data_da_abrogante" not in iv[1]["flag"]
        and "efficacia_differita" not in iv[1]["flag"]
        and "data_incerta" not in iv[1]["flag"]
    )
    f = _storico("2027-01-01", "dlgs-2025-123", dal_iv="2027-01-01")
    cont, righe = AD.risolvi_date_annessi([f], {"dlgs-2025-123": "2027-01-01"}, spenta)
    assert righe[0]["futuro"] == 1 and "futuro" in f["partizioni"][A1]["intervalli"][1]["flag"]
    r = _storico("1990-01-01", None, serie_romana=True)
    AD.risolvi_date_annessi([r], {}, spenta)
    assert "abrogante_serie_romana" not in r["partizioni"][A1]["intervalli"][1]["flag"]
    from pathlib import Path

    import yaml

    prod = yaml.safe_load(open(Path(__file__).resolve().parents[2] / "configs" / "annexes.yaml", encoding="utf-8"))
    assert prod["date_annessi"]["regola_d5"] is False
