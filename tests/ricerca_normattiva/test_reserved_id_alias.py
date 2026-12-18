"""Tests for `parser.config`, `parser.punti_allegati`, `ricerca_normattiva.reading` and other modules."""

import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from parser import config as C
from parser import punti_allegati as PA
from ricerca_normattiva import reading as P
from ricerca_normattiva import storicizza as S

ALIAS = {"dlgs-2008-04-09": "dlgs-2008-81"}


@pytest.fixture
def con_alias(monkeypatch):
    vero = C.carica()
    monkeypatch.setattr(C, "carica", lambda *a: dict(vero, alias_atti=ALIAS))


def test_stesso_atto_alias(con_alias):
    assert C.stesso_atto("dlgs-2008-81", "dlgs-2008-04-09")
    assert C.stesso_atto("dlgs-2008-81", "dlgs-2008-81")
    assert not C.stesso_atto("dlgs-2008-81", "dlgs-2008-04-10")
    assert not C.stesso_atto("dlgs-2008-04-09", "dlgs-2008-81")


def test_senza_alias_le_correzioni_dell_81_non_valgono_per_l_id_con_la_data():
    assert C.carica()["alias_atti"] == {}
    assert PA.correzioni_per("dlgs-2008-04-09", "IV") == []


IV_V0 = [
    "1. AMBIENTI DI LAVORO",
    "1.8 Posti di lavoro e di passaggio e luoghi di lavoro esterni",
    "1.8.7. Quando i lavoratori occupano posti di lavoro all'aperto, questi devono essere strutturati in modo "
    "tale che i "
    "lavoratori:",
    "1.8 . 7. I sono protetti contro gli agenti atmosferici e, se necessario, contro la caduta di oggetti;",
    "1.9 Microclima",
    "1.9.1 Aerazione dei luoghi di lavoro chiusi",
    "1.9 .3 Umidita'",
    "1.9.3.1 Nei locali chiusi di lavoro delle aziende industriali nelle quali l'umidita' dell'aria ...",
    "5. MEZZI DI PRONTO SOCCORSO",
    "5.5. Cassetta di pronto soccorso:",
    "5.5. I . Sono obbligate a tenere una cassetta di pronto soccorso:",
    "5.5.1.1. le aziende industriali, che occupano fino a 5 dipendenti;",
]


def test_81_allegato_iv_v0_v5_con_l_id_del_parser(con_alias):
    figli = [("paragrafo", t) for t in IV_V0]
    _, an, _ = PA.piano(figli, [])
    assert sorted(a["chiave"] for a in an if a["tipo"] == "duplicato") == ["pt-1-8", "pt-1-9", "pt-5-5"]
    corr = PA.correzioni_per("dlgs-2008-04-09", "IV")
    assert {c["numero"] for c in corr if c["tipo"] == "numero"} >= {"1.8.7.1", "1.9.3", "5.5.1"}
    r, an, usate = PA.piano(figli, corr)
    assert not [a for a in an if a["tipo"] == "duplicato"]
    assert sorted(c["numero"] for c in usate) == ["1.8.7.1", "1.9.3", "5.5.1"]
    chiavi = {u.chiave for u in PA._tutte(r)}
    assert {"pt-1-8-7-1", "pt-1-9-3", "pt-5-5-1"} <= chiavi


def test_gazzetta_non_pertinente_se_nessun_paragrafo_c_e(con_alias, monkeypatch):
    al = {"tipo": "allegato", "num": "XXI", "figli": [{"tipo": "paragrafo", "testo": "testo del 2008, diverso"}]}
    interno = {}
    monkeypatch.setattr(PA, "piano", lambda *a, **k: None)
    assert PA.applica(al, "dlgs-2008-04-09", interno) is False
    np_ = interno["punti_allegati"]["gazzetta_non_pertinenti"]
    assert len(np_) == 1 and np_[0]["atto_voce"] == "dlgs-2008-81" and np_[0]["allegato"] == "XXI"


def test_gazzetta_parziale_resta_errore(monkeypatch):
    voce = {
        "atto": "x",
        "allegato": "21",
        "edizione": "e",
        "gazzetta": {"radice": "r", "file": "f", "sha256": "0", "pagine": [1], "descrizione": "GU"},
        "paragrafi": [{"akn": "a) uno; b)", "modifiche": []}, {"akn": "c) due; d)", "modifiche": []}],
    }
    monkeypatch.setattr(PA, "carica", lambda: {"correzioni_dalla_gazzetta": [voce]})
    monkeypatch.setattr("parser.config.percorso", lambda r: Path("/nessuno"))
    al = {"tipo": "allegato", "num": "XXI", "figli": [{"tipo": "paragrafo", "testo": "a) uno; b)"}]}
    with pytest.raises(Exception):
        PA.dalla_gazzetta(al, "x")


def test_alias_riservati_scrive_la_mappa_e_non_ripete_le_voci(tmp_path):
    import yaml

    t = "\n".join(
        [
            "atti:",
            "- id: dlgs-2008-81",
            "  estremi: {tipo: dlgs, numero: 81}",
            "- id: legge-1990-1",
            "punti_allegati:",
            "  titolo_massimo: 150",
            "  correzioni:",
            "    - atto: dlgs-2008-81",
            '      allegato: "4"',
            "      tipo: numero",
            "correzioni_dalla_gazzetta:",
            "  - atto: dlgs-2008-81",
            '    allegato: "21"',
            "alias_atti: {}",
            "",
        ]
    )
    fr = tmp_path / "frame.tsv"
    fr.write_text(
        "codice\ttipo\tanno\tdecennio\tdenominazione\tdata_atto\tnumero\tgu\tcartella\tn_versioni\tbytes_xml\tzip\n"
        "008G0104\tPLL\t2008\t2000\tDECRETO LEGISLATIVO\t20080409\t81\t2008-04-30\tx\t65\t1\tz\n"
        "090U0002\tPLE\t1990\t1990\tLEGGE\t19900105\t2\t1990-01-06\tx\t1\t1\tz\n",
        encoding="utf-8",
    )
    y = yaml.safe_load(P.alias_riservati(t, str(fr)))
    assert y["alias_atti"] == ALIAS
    assert [c["atto"] for c in y["punti_allegati"]["correzioni"]] == ["dlgs-2008-81"]
    assert [c["atto"] for c in y["correzioni_dalla_gazzetta"]] == ["dlgs-2008-81"]
    with pytest.raises(ValueError):
        P.alias_riservati(t.replace("alias_atti: {}", "altro: 1"), str(fr))
    t2 = t.replace("- id: legge-1990-1", "- id: dlgs-1996-493\n- id: dlgs-1996-494")
    riga = "%s\tPLL\t1996\t1990\tDECRETO LEGISLATIVO\t19960814\t%s\t1996-09-23\tx\t1\t1\tz\n"
    fr.write_text(
        fr.read_text(encoding="utf-8") + riga % ("096G0548", "493") + riga % ("096G0549", "494"), encoding="utf-8"
    )
    assert yaml.safe_load(P.alias_riservati(t2, str(fr)))["alias_atti"] == ALIAS


def _p(testo, padre="legge-2000-1"):
    return ["comma", "1", "1.", None, testo, None, None, padre]


def _scrivi(tmp_path, versioni):
    L = tmp_path / "lavoro" / "PLE_2000_000U0001"
    (L / "stor").mkdir(parents=True)
    (L / "akn").mkdir()
    (L / "registro.yaml").write_text(
        json.dumps({"atti": [{"estremi": {"tipo": "legge", "data": "2000-01-01", "numero": "1"}}]})
    )
    ver = []
    for j, (ini, R, parts) in enumerate(versioni):
        ver.append({"V": j, "inizio": ini, "R": R, "espressione": "20000105" if ini is None else ini})
        rec = {
            "j": j,
            "V": j,
            "inizio": S.iso(ini),
            "R": S.iso(R),
            "espressione": "2000-01-05" if ini is None else S.iso(ini),
        }
        if parts is None:
            rec["manca"] = "uscita del parser assente: FileNotFoundError"
        else:
            rec.update(
                {"data_espressione": "2000-01-05", "partizioni": parts, "vigenza_atto": None, "ref": [], "ins": {}}
            )
        with gzip.open(L / "stor" / ("V%d.json.gz" % j), "wt", encoding="utf-8") as f:
            json.dump(rec, f)
    (L / "akn" / ("000U0001_%s.xml" % versioni[-1][1])).write_bytes(b"<akomaNtoso/>")
    return {"L": str(L), "D": str(tmp_path), "id": "legge-2000-1", "codice": "000U0001", "ver": ver}


def test_versioni_iniziali_rosse_lasciano_un_intervallo_non_letto(tmp_path):
    a = "legge-2000-1/art-1/co-1"
    ctx = _scrivi(
        tmp_path, [(None, "20041231", None), ("20050101", "20091231", None), ("20100101", "20261031", {a: _p("t")})]
    )
    st = S.storicizza_atto({}, ctx)
    iv = st["partizioni"][a]["intervalli"]
    assert [(x["dal"], x["al"], x["stato"]) for x in iv] == [
        ("2000-01-05", "2009-12-31", "non_letto"),
        ("2010-01-01", None, "vigente"),
    ]
    assert iv[0]["flag"] == ["non_letto"] and iv[0]["versioni"] == [0, 1]
    assert "inserito" not in iv[1]["flag"] and "dopo_non_letto" in iv[1]["flag"]
    assert not st["verde"] and len(st["rossi"]) == 2


def test_partizione_nuova_dopo_un_buco_in_mezzo(tmp_path):
    a, b = "legge-2000-1/art-1/co-1", "legge-2000-1/art-2/co-1"
    ctx = _scrivi(
        tmp_path,
        [
            (None, "20041231", {a: _p("t")}),
            ("20050101", "20091231", None),
            ("20100101", "20261031", {a: _p("t"), b: _p("nuovo")}),
        ],
    )
    st = S.storicizza_atto({}, ctx)
    ib = st["partizioni"][b]["intervalli"]
    assert [(x["dal"], x["al"], x["stato"]) for x in ib] == [
        ("2005-01-01", "2009-12-31", "non_letto"),
        ("2010-01-01", None, "vigente"),
    ]
    assert set(ib[1]["flag"]) == {"dopo_non_letto", "inserito"}
    ia = st["partizioni"][a]["intervalli"]
    assert len(ia) == 1 and ia[0]["buchi"] == [1]


def test_senza_versioni_rosse_nulla_cambia(tmp_path):
    a = "legge-2000-1/art-1/co-1"
    ctx = _scrivi(tmp_path, [(None, "20041231", {a: _p("t")}), ("20050101", "20261031", {a: _p("t2")})])
    st = S.storicizza_atto({}, ctx)
    assert [x["stato"] for x in st["partizioni"][a]["intervalli"]] == ["vigente", "vigente"] and st["verde"]


@pytest.mark.parametrize(
    "nome,forma",
    [
        ("Tabelle", "tabelle"),
        ("Tabella organica", "tabelle"),
        ("Stato di previsione", "stato_di_previsione"),
        ("Stati di previsione", "stato_di_previsione"),
        ("Stato di prima previsione", "stato_di_previsione"),
        ("Tariffa", "tariffa"),
        ("Accordo", "trattati_italiano"),
        ("Convenzione", "trattati_italiano"),
        ("Scambio di note", "trattati_italiano"),
        ("Accordo Collettivo", "trattati_italiano"),
        ("Convenzione-Protocollo", "trattati_italiano"),
        ("Convention", "trattati_altre_lingue"),
        ("Accord", "trattati_altre_lingue"),
        ("Agreement", "trattati_altre_lingue"),
        ("Protocole", "trattati_altre_lingue"),
        ("Traité", "trattati_altre_lingue"),
        ("Statuto-Tabella", "statuto_regolamento"),
        ("Regolamento-Modelli", "statuto_regolamento"),
        ("Contratto collettivo", "contratto"),
        ("Ruolo organico", "ruolo_pianta"),
        ("Pianta organica", "ruolo_pianta"),
        ("Modificazioni", "modificazioni"),
        ("Varianti", "modificazioni"),
        ("Prospetto", "prospetti"),
        ("Quadro", "prospetti"),
        ("Elenchi", "prospetti"),
        ("Modelli", "prospetti"),
        ("Tabelle-Tabella B", "tabelle"),
        ("Tariffa A", "tariffa"),
    ],
)
def test_forma_ricerca(nome, forma):
    from parser.lettori.akn import forma_ricerca

    assert forma_ricerca(nome) == forma


@pytest.mark.parametrize(
    "nome",
    [
        "Convenzione-art. 1",
        "Stato di previsione della spesa del Ministero",
        "Allegato",
        "Allegato 3",
        "Note",
        "Testo in lingua tedesca del regolamento",
    ],
)
def test_forma_ricerca_no(nome):
    from parser.lettori.akn import forma_ricerca

    assert forma_ricerca(nome) is None


@pytest.mark.parametrize(
    "testo",
    [
        "Tabella ((PROVVEDIMENTO ABROGATO DAL D.L. 22 DICEMBRE 2008, N. 200, CONVERTITO CON MODIFICAZIONI DALLA "
        "L. 18 FEBBRAIO "
        "2009, N. 9))",
        "Regolamento-art. 1 ((PROVVEDIMENTO ABROGATO DAL D.LGS. 13 DICEMBRE 2010, N. 212 ))",
        "Statuto Cassa pensioni per personale ferrovie dello Stato-art. 1 ((PROVVEDIMENTO ABROGATO DAL D.P.R. "
        "13 DICEMBRE 2010, "
        "N. 248 ))",
        "Tabella organica ((PROVVEDIMENTO ABROGATO DAL D.P.R. 13 DICEMBRE 2010, N. 248 ))",
        "Elenco ((PROVVEDIMENTO ABROGATO DAL D.P.R. 13 DICEMBRE 2010, N. 248 ))",
        "Elenco PROVVEDIMENTO ABROGATO DAL D.P.R. 13 DICEMBRE 2010, N. 248",
        "Stato di previsione PROVVEDIMENTO ABROGATO DAL D.L. 22 DICEMBRE 2008, N. 200",
    ],
)
def test_intestazione_prima_del_segnaposto_e_partizione_intera(testo):
    from parser import vigenza as V

    assert V.intero({"tipo": "allegato", "testo": None, "figli": [{"tipo": "paragrafo", "testo": testo}]})


@pytest.mark.parametrize(
    "testo",
    [
        "Tabella dei valori ((1))",
        "Tabella A Valori di riferimento",
        "Regolamento-art. 1 Il presente regolamento ((PROVVEDIMENTO ABROGATO DAL D.LGS. 1/2010))",
    ],
)
def test_testo_vero_non_e_segnaposto(testo):
    from parser import vigenza as V

    assert not V.intero({"tipo": "allegato", "testo": None, "figli": [{"tipo": "paragrafo", "testo": testo}]})


def test_segnaposto_su_due_righe_dopo_l_intestazione():
    from parser import vigenza as V

    al = {
        "tipo": "allegato",
        "testo": None,
        "figli": [
            {"tipo": "paragrafo", "testo": "Tabella PROVVEDIMENTO ABROGATO DAL D.L. 22 DICEMBRE 2008, N. 200,"},
            {"tipo": "paragrafo", "testo": "CONVERTITO CON MODIFICAZIONI DALLA L. 18 FEBBRAIO 2009, N. 9"},
        ],
    }
    assert V.intero(al)
