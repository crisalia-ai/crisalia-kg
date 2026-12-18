"""Tests for `parser.config`, `parser.punti_allegati`, `parser.vigenza` and other modules."""

import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_reserved_id_alias import _p, _scrivi

from parser import config as C
from parser import punti_allegati as PA
from parser import vigenza as VG
from ricerca_normattiva import storicizza as S

ALIAS = {"dlgs-2008-04-09": "dlgs-2008-81"}


@pytest.fixture
def con_alias(monkeypatch):
    vero = C.carica()
    monkeypatch.setattr(C, "carica", lambda *a: dict(vero, alias_atti=ALIAS))


TESTA = [
    "1. Caratteristiche intrinseche",
    "1.1. Forma e colori dei cartelli da impiegare sono definiti al punto 3, in funzione del loro oggetto specifico.",
    "2. Condizioni d'impiego",
    "2.1. I cartelli vanno sistemati tenendo conto di eventuali ostacoli, ad un'altezza e in una posizione "
    "appropriata.",
    "2.2. Il cartello va rimosso quando non sussiste piu' la situazione che ne giustificava la presenza.",
]
XXV_V0 = TESTA + [
    "3. Cartelli da utilizzare",
    "3.1 Cartelli di divieto- Caratteristiche intrinseche:",
    "- forma rotonda;",
    "- pittogramma nero su fondo bianco; bordo e banda rossi (il rosso deve coprire almeno il 35% della superficie "
    "del cartello).",
    "3. Cartelli da utilizzare",
    "3.1. Cartelli di divieto Caratteristiche intrinseche:",
    "- forma rotonda,",
    "- pittogramma nero su fondo bianco; bordo e banda rossi.",
]
XXV_V6 = TESTA + XXV_V0[-4:]


def test_81_allegato_xxv_v0_v5_punto_3_ripetuto(con_alias):
    figli = [("paragrafo", t) for t in XXV_V0]
    _, an, _ = PA.piano(figli, [])
    assert sorted(a["chiave"] for a in an if a["tipo"] == "duplicato") == ["pt-3", "pt-3-1"]
    corr = PA.correzioni_per("dlgs-2008-04-09", "XXV")
    assert len(corr) == 2 and {c["tipo"] for c in corr} == {"testo"}
    r, an, usate = PA.piano(figli, corr)
    assert not [a for a in an if a["tipo"] == "duplicato"]
    assert sorted(c["paragrafo"] for c in usate) == [
        "3. Cartelli da utilizzare",
        "3.1 Cartelli di divieto- Caratteristiche",
    ]
    u = {x.chiave: x for x in PA._tutte(r)}
    assert {"pt-3", "pt-3-1"} <= set(u)
    assert XXV_V0[u["pt-3-1"].indice].startswith("3.1. Cartelli di divieto Caratteristiche")


def test_81_allegato_xxv_dalla_v6_le_correzioni_non_si_applicano(con_alias):
    figli = [("paragrafo", t) for t in XXV_V6]
    corr = PA.correzioni_per("dlgs-2008-04-09", "XXV")
    r, an, usate = PA.piano(figli, corr)
    assert usate == [] and not [a for a in an if a["tipo"] == "duplicato"]
    r0, _, _ = PA.piano(figli, [])
    assert [x.chiave for x in PA._tutte(r)] == [x.chiave for x in PA._tutte(r0)]
    assert {"pt-3", "pt-3-1"} <= {x.chiave for x in PA._tutte(r)}


AKN_81 = (
    b'<?xml version="1.0" encoding="UTF-8"?><akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0">'
    b'<act name="monovigente"><meta><identification source=""><FRBRWork><FRBRdate date="2008-04-09" name=""/></FRBRWork>'
    b'<FRBRExpression><FRBRthis value="/akn/it/act/decreto_legislativo/stato/2008-04-09/81/ita@2008-05-15/!main"/>'
    b'<FRBRdate date="2008-05-15" name=""/></FRBRExpression><FRBRManifestation><FRBRdate date="2008-04-09" name=""/>'
    b'</FRBRManifestation></identification><publication date="2008-04-30" name="" number="101" showAs=""/>'
    b'<lifecycle source=""><eventRef date="2008-04-30" eId="eventRef_0" source="ro1"/></lifecycle></meta><body/></act>'
    b"</akomaNtoso>"
)


def test_data_espressione_xml():
    assert S.data_espressione_xml(AKN_81) == "2008-05-15"
    assert S.data_espressione_xml(b"<akomaNtoso><act><meta/><body/></act></akomaNtoso>") is None


def test_versione_senza_uscita_prende_la_data_dell_espressione_dall_akn(tmp_path):
    L = tmp_path / "PLL_2008_008G0104"
    (L / "akn").mkdir(parents=True)
    (L / "registro.yaml").write_text(
        json.dumps({"atti": [{"estremi": {"tipo": "dlgs", "data": "2008-04-09", "numero": "81"}}]})
    )
    (L / "akn" / "008G0104_20080802.xml").write_bytes(AKN_81)
    ctx = {
        "L": str(L),
        "id": "dlgs-2008-04-09",
        "codice": "008G0104",
        "ver": [{"V": 0, "inizio": None, "R": "20080802", "espressione": "2008-04-30"}],
    }
    S.raccogli_versione(ctx, 0, str(tmp_path / "uscita_assente"))
    rec = json.load(gzip.open(L / "stor" / "V0.json.gz", "rt", encoding="utf-8"))
    assert rec["manca"].startswith("uscita del parser assente")
    assert rec["data_espressione"] == "2008-05-15" and rec["data_espressione_da"] == "akn_senza_uscita"


def test_v0_letta_parte_dall_entrata_in_vigore(tmp_path):
    a = "legge-2000-1/art-1/co-1"
    ctx = _scrivi(tmp_path, [(None, "20041231", {a: _p("t")}), ("20050101", "20261031", {a: _p("t2")})])
    p = Path(ctx["L"]) / "stor" / "V0.json.gz"
    rec = json.load(gzip.open(p, "rt", encoding="utf-8"))
    rec["data_espressione"] = "2000-01-20"
    with gzip.open(p, "wt", encoding="utf-8") as f:
        json.dump(rec, f)
    st = S.storicizza_atto({}, ctx)
    assert st["versioni"][0]["dal"] == "2000-01-20"
    assert st["partizioni"][a]["intervalli"][0]["dal"] == "2000-01-20"
    assert st["intervalli_atto"][0]["dal"] == "2000-01-20"


def test_v0_non_letta_il_non_letto_parte_dall_entrata_in_vigore(tmp_path):
    a = "legge-2000-1/art-1/co-1"
    ctx = _scrivi(tmp_path, [(None, "20041231", None), ("20050101", "20261031", {a: _p("t")})])
    p = Path(ctx["L"]) / "stor" / "V0.json.gz"
    rec = json.load(gzip.open(p, "rt", encoding="utf-8"))
    st0 = S.storicizza_atto({}, ctx)
    assert st0["partizioni"][a]["intervalli"][0]["dal"] == "2000-01-05"
    rec["data_espressione"] = "2000-01-20"
    with gzip.open(p, "wt", encoding="utf-8") as f:
        json.dump(rec, f)
    st = S.storicizza_atto({}, ctx)
    iv = st["partizioni"][a]["intervalli"]
    assert [(x["dal"], x["al"], x["stato"]) for x in iv] == [
        ("2000-01-20", "2004-12-31", "non_letto"),
        ("2005-01-01", None, "vigente"),
    ]


TABELLE = [
    "Tabella A. Spese ordinarie",
    "1. Personale",
    "2. Materiale",
    "Tabella B. Spese straordinarie",
    "1. Lavori",
    "2. Arredi",
]


def _allegato(nome):
    return {
        "tipo": "allegato",
        "num": "senza-numero-1",
        "_prov": {"nome": nome},
        "figli": [{"tipo": "paragrafo", "testo": t} for t in TABELLE],
    }


@pytest.fixture
def con_duplicato(monkeypatch):
    vero = PA.piano

    def finto(figli, corr):
        r, an, us = vero(figli, corr)
        return r, an + [{"tipo": "duplicato", "chiave": "lett-a", "volte": 2, "paragrafi": [1, 4]}], us

    monkeypatch.setattr(PA, "piano", finto)


def test_forma_di_ricerca_con_id_ripetuti_resta_a_paragrafi(con_duplicato):
    al, interno = _allegato("Tabelle"), {}
    assert PA.forma_di_ricerca(al) == "tabelle"
    assert PA.applica(al, "legge-1900-1", interno) is False
    assert [f["tipo"] for f in al["figli"]] == ["paragrafo"] * len(TABELLE)
    ((p,),) = [interno["punti_allegati"]["piatti"]]
    assert p["allegato"] == "senza-numero-1" and p["prova"] == "lett-a ×2" and "B7-2" in p["motivo"]


def test_senza_forma_di_ricerca_gli_id_ripetuti_lasciano_l_allegato_piatto(con_duplicato):
    assert PA.forma_di_ricerca(_allegato("Allegato A")) is None
    al, interno = _allegato("Allegato A"), {}
    assert PA.applica(al, "legge-1900-1", interno) is False
    assert [f["tipo"] for f in al["figli"]] == ["paragrafo"] * len(TABELLE)
    assert "N1 correzione 2" in interno["punti_allegati"]["piatti"][0]["motivo"]


def test_forma_di_ricerca_senza_id_ripetuti_ha_i_punti():
    al = {
        "tipo": "allegato",
        "num": "senza-numero-1",
        "_prov": {"nome": "Tabelle"},
        "figli": [{"tipo": "paragrafo", "testo": t} for t in TABELLE[:3]],
    }
    assert PA.applica(al, "legge-1900-1", {}) is True


def test_d1_sul_contenitore_del_profilo_una_voce_per_articolo(tmp_path):
    f = tmp_path / "088G0103_20101008.xml"
    f.write_bytes(b"<akomaNtoso/>")
    nodo = {"id": "dec-1988-62/all-1", "figli": [{"id": "dec-1988-62/all-1/art-1"}, {"id": "dec-1988-62/all-1/art-2"}]}
    prov = {
        "dec-1988-62/all-1": dict(VG.PROV_CONTENITORE_RICERCA),
        "dec-1988-62/all-1/art-1": {"nome": "Regolamento-art. 1"},
        "dec-1988-62/all-1/art-2": {"nome": "Regolamento-art. 2"},
    }
    reg = {
        "testo_fonte": {"dec-1988-62/all-1/art-1/co-1": {"t": 1}, "all-1/art-2": {"t": 2}},
        "apparato": {},
        "scartato": [{"dove": "dec-1988-62/all-1", "motivo": "x"}],
        "spostato": [],
    }
    interno = {}
    VG._voci_per_articolo(interno, "dec-1988-62", nodo, prov, reg, f)
    v = interno["altre_fonti"]
    assert [x["dove"] for x in v] == [["dec-1988-62/all-1/art-1"], ["dec-1988-62/all-1/art-2"]]
    assert [x["nel_file"] for x in v] == [{"nome": "Regolamento-art. 1"}, {"nome": "Regolamento-art. 2"}]
    assert list(v[0]["registri"]["testo_fonte"]) == ["dec-1988-62/all-1/art-1/co-1"]
    assert list(v[1]["registri"]["testo_fonte"]) == ["all-1/art-2"]
    assert (
        v[0]["registri"]["scartato"] == [{"dove": "dec-1988-62/all-1", "motivo": "x"}]
        and v[1]["registri"]["scartato"] == []
    )
    assert all(x["motivo"] == "versione_giorno_prima" and x["parte"] == "tutto" for x in v)


def test_d1_sul_contenitore_i_segnaposto_vanno_all_articolo_da_cui_vengono():
    nodo = {
        "id": "rd-1870-5591/all-1",
        "figli": [
            {
                "id": "rd-1870-5591/all-1/art-1",
                "etichetta": "Regolamento-art. 1",
                "testo": "((PROVVEDIMENTO ABROGATO DAL D.LGS. 13 DICEMBRE 2010, N. 212))",
                "figli": [],
            },
            {
                "id": "rd-1870-5591/all-1/art-2",
                "testo": "((PROVVEDIMENTO ABROGATO DAL D.LGS. 13 DICEMBRE 2010, N. 212))",
                "figli": [],
            },
        ],
    }
    assert VG._pezzi_per_articolo(nodo, "rd-1870-5591/all-1") == [
        ("rd-1870-5591/all-1/art-1", "Regolamento-art. 1"),
        ("rd-1870-5591/all-1/art-1", "((PROVVEDIMENTO ABROGATO DAL D.LGS. 13 DICEMBRE 2010, N. 212))"),
        ("rd-1870-5591/all-1/art-2", "((PROVVEDIMENTO ABROGATO DAL D.LGS. 13 DICEMBRE 2010, N. 212))"),
    ]
    assert [p for _, p in VG._pezzi_per_articolo(nodo, "x")] == VG._testi_ed_etichette(nodo)
