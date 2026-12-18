"""Tests for `ricerca_normattiva.correggi`."""

import os

import pytest
from test_correggi_regole import RADICE, SEP, atto, costruisci, iv, leggi, nov, sha

from ricerca_normattiva import correggi as C

ESPR32 = os.path.join(RADICE, "configs", "corrections.yaml")
ESPR31 = os.path.join(RADICE, "configs", "corrections.yaml")
TUTTE = ("r0", "r1", "r1b", "r2", "r3", "r3b", "r4", "r5", "r6", "r8")
Z1F = "solo_in_versione_sostituita_stesso_giorno"


def esegui32(tmp, d, regole, espr=ESPR32, out="out", nuove=True):
    cfg = str(tmp / ("c_%s.yaml" % out))
    r = {k: int(k in regole) for k in (TUTTE if nuove else C.REGOLE)}
    open(cfg, "w").write("regole:\n  espressioni: %s\n" % espr + "".join("  %s: %s\n" % kv for kv in r.items()))
    return C.esegui(d, str(tmp / out), cfg, ambiente={})


def test_r1b_articolo_decaduto_all_inizio_dell_intervallo(tmp_path):
    DEC = "DECRETO DECADUTO; I SUOI EFFETTI SONO STATI FATTI SALVI DALLA L. 14 LUGLIO 2008, N. 123"
    a, b, c = "dl-2008-107", "dl-2007-118", "dl-2012-87"
    ints = [
        iv(a + "/art-5", 0, "2008-06-17", "2008-08-16", rub="Rimborsi", imp="r"),
        iv(a + "/art-5", 1, "2008-08-17", "", imp="v"),
        iv(a + "/art-5/co-1", 0, "2008-06-17", "2008-08-16", testo="Il rimborso"),
        iv(a + "/art-5/co-1", 1, "2008-08-17", "", testo=DEC),
        iv(a + "/art-6", 0, "2008-06-17", "", imp="v"),
        iv(a + "/art-6/co-1", 0, "2008-06-17", "", testo="testo vero"),
        iv(b + "/art-2", 0, "2007-08-04", "", imp="v"),
        iv(b + "/art-2/co-1", 0, "2007-08-04", "2007-10-03", testo="Il presente decreto"),
        iv(b + "/art-2/co-1", 1, "2007-10-04", "", testo="DECRETO DECADUTO"),
        iv(c + "/art-1", 0, "2012-06-28", "", rub="Rubrica", imp="r1"),
        iv(c + "/art-1/co-1", 0, "2012-06-28", "", testo="((DECRETO DECADUTO))"),
        iv(c + "/art-2", 0, "2012-06-28", "", testo="DECRETO DECADUTO"),
        iv(c + "/all-1", 0, "2012-06-28", "", testo="Tabella vera"),
        iv(c + "/all-1/par-1", 0, "2012-06-28", "", testo="DECRETO DECADUTO"),
    ]
    d = costruisci(tmp_path, atti=[atto(a), atto(b), atto(c)], ints=ints)
    m = esegui32(tmp_path, d, ["r1", "r1b"])
    I = {r["id"]: r for r in leggi(tmp_path, "nodi_intervallo")}
    r = I[a + "/art-5@2008-08-17#1"]
    assert (r["stato"], r["stato_fonte"], r["ricavato"], r["regole_v31"]) == (
        "decaduto",
        "vigente",
        "true",
        "R1b",
    ) and "decaduto_da_testo" in r["flag"].split(SEP)
    assert I[a + "/art-5@2008-06-17#0"]["stato"] == "vigente" and I[a + "/art-6@2008-06-17#0"]["stato"] == "vigente"
    assert I[b + "/art-2@2007-08-04#0"]["stato"] == "vigente"
    assert I[c + "/art-1@2012-06-28#0"]["stato"] == "decaduto" and I[c + "/art-2@2012-06-28#0"]["regole_v31"] == "R1"
    assert I[c + "/all-1@2012-06-28#0"]["stato"] == "vigente"
    assert I[c + "/art-1/co-1@2012-06-28#0"]["regole_v31"] == "R1"
    assert len(I) == len(ints)
    A = {x["id"]: x for x in leggi(tmp_path, "nodi_atto")}
    assert A[c]["stato_vigenza_ricavato"] == ""
    cont = m["correggi"]["contatori"]
    assert (
        cont["V32_R1b_intervalli"] == 2
        and cont["V31_R1_intervalli"] == 5
        and m["correggi"]["verifica_uscita"]["r1b_decaduti"] == 2
    )
    assert m["correggi"]["regole"]["r1b"] == 1


def test_r1b_definizione_a_con_la_rubrica(tmp_path):
    c = "dl-2012-87"
    ints = [
        iv(c + "/art-1", 0, "2012-06-28", "", rub="Rubrica", imp="r1"),
        iv(c + "/art-1/co-1", 0, "2012-06-28", "", testo="DECRETO DECADUTO"),
        iv(c + "/art-5", 0, "2012-06-28", "", rub="Altra", imp="r5"),
        iv(c + "/art-5/co-1", 0, "2012-06-28", "", testo="DECRETO DECADUTO"),
    ]
    d = costruisci(tmp_path, atti=[atto(c)], ints=ints)
    m = esegui32(tmp_path, d, ["r1", "r1b"])
    A = {x["id"]: x for x in leggi(tmp_path, "nodi_atto")}
    assert A[c]["stato_vigenza_ricavato"] == "decaduto" and A[c]["data_stato_ricavato"] == "2012-06-28"
    assert m["correggi"]["contatori"]["V31_R1_atti_interamente_decaduti"] == 1
    assert A[c]["regole_v31"].split(SEP) == ["R1", "R1b"]
    d2 = costruisci(tmp_path / "x", atti=[atto(c)], ints=ints)
    assert "V31_R1_atti_interamente_decaduti" not in esegui32(tmp_path / "x", d2, ["r1"])["correggi"]["contatori"]


def test_r1b_guardie(tmp_path):
    d = costruisci(tmp_path, atti=[atto("dl-2000-1")], ints=[iv("dl-2000-1/art-1", 0, "2000-01-01", "")])
    with pytest.raises(SystemExit, match="richiede regole.r1"):
        esegui32(tmp_path, d, ["r1b"])
    sparse = [
        iv("dl-2000-1/art-1", 0, "2000-01-01", ""),
        iv("dl-2000-2/art-1", 0, "2000-01-01", ""),
        iv("dl-2000-1/art-2", 0, "2000-01-01", ""),
    ]
    d = costruisci(tmp_path / "b", atti=[atto("dl-2000-1"), atto("dl-2000-2")], ints=sparse)
    with pytest.raises(SystemExit, match="atto non contiguo"):
        esegui32(tmp_path / "b", d, ["r1", "r1b"])


def test_r0_gemelli_nello_stesso_atto(tmp_path):
    a, b = "legge-1994-747", "legge-1995-1"
    z = lambda p, imp, testo="x", rub="": iv(
        p, 0, "1995-01-11", "1995-01-11", stato="sostituito_stesso_giorno", imp=imp, testo=testo, rub=rub, flag=Z1F
    )
    ints = [
        z(a + "/all-senza-numero-251/par-240", "h1"),
        z(a + "/all-senza-numero-252/par-1", "h2"),
        z(a + "/all-senza-numero-252/par-2", "vuota", testo=""),
        iv(a + "/all-senza-numero-253/par-240", 0, "1995-01-11", "", imp="h1", testo="x"),
        iv(a + "/all-senza-numero-254/par-9", 0, "1995-01-11", "", imp="h1", testo="x"),
        iv(a + "/all-senza-numero-254/par-10", 0, "1995-01-11", "", imp="vuota"),
        iv(a + "/all-senza-numero-255/par-1", 0, "1995-01-12", "", imp="h2", testo="y"),
        iv(b + "/art-1", 0, "1995-01-11", "", imp="h2", testo="y"),
    ]
    d = costruisci(tmp_path, atti=[atto(a), atto(b)], ints=ints)
    m = esegui32(tmp_path, d, ["r0"])
    I = {r["id"]: r for r in leggi(tmp_path, "nodi_intervallo")}
    r = I[a + "/all-senza-numero-251/par-240@1995-01-11#0"]
    assert (r["stato"], r["stato_fonte"], r["ricavato"], r["regole_v31"], r["n_gemelli"]) == (
        "duplicato_rinumerazione",
        "sostituito_stesso_giorno",
        "true",
        "R0",
        "2",
    )
    assert r["gemello"] == a + "/all-senza-numero-253/par-240@1995-01-11#0" and r["flag"].split(SEP) == [
        Z1F,
        "duplicato_rinumerazione",
    ]
    for p in ("252/par-1", "252/par-2"):
        x = I[a + "/all-senza-numero-%s@1995-01-11#0" % p]
        assert x["stato"] == "sostituito_stesso_giorno" and x["gemello"] == "" and x["stato_fonte"] == ""
    assert len(I) == len(ints) and len(leggi(tmp_path, "archi_ha_intervallo")) == len(ints)
    c = m["correggi"]["contatori"]
    assert (
        c["V32_R0_z1"] == 3
        and c["V32_R0_duplicati"] == 1
        and c["V32_R0_senza_gemello"] == 1
        and c["V32_R0_z1_vuoti_senza_gemello"] == 1
    )
    assert (
        m["correggi"]["verifica_uscita"]["r0_z1_con_gemello"] == 1
        and m["correggi"]["verifica_uscita"]["r0_z1_con_gemello_ancora_z1"] == 0
    )


@pytest.mark.parametrize(
    "fine,testo,classe",
    [
        (
            "dec-1992-576/all-2",
            "((ALLEGATO II PRESCRIZIONI TECNICHE 1. Le prescrizioni tecniche sono quelle ... la serie di modifiche 01",
            "inserimento",
        ),
        (
            "legge-2000-317/all-3",
            "((MODIFICHE ALLA TABELLA A ALLEGATA ALLA LEGGE 23 DICEMBRE 1999, n. 489, CONCERNENTE LE UNITA'",
            "inserimento",
        ),
        (
            "dpr-1965-1124",
            "(( NUOVA TABELLA DELLE MALATTIE PROFESSIONALI E SUCCESSIVE MODIFICAZIONI ED INTEGRAZIONI ))",
            "inserimento",
        ),
        (
            "dpr-1955-797/annesso-testo-unico-tabella-h",
            "((TABELLA H. ASSEGNI FAMILIARI (e successive modificazioni)",
            "inserimento",
        ),
        (
            "dlgs-2005-217/art-132-bis",
            "((IL D.LGS. 6 OTTOBRE 2018, N. 127 HA DISPOSTO LA TOTALE MODIFICA DEL PRESENTE PROVVEDIMENTO))",
            "modifica",
        ),
        (
            "rdl-1919-1759/art-10",
            "((ARTICOLO NON PIU' PREVISTO DAL REGIO D.L. 1923, CONVERTITO SENZA MODIFICAZIONI DALLA L. 1925))",
            "modifica",
        ),
        ("dlgs-2001-1/art-3", "((COMMA AGGIORNATO, vedi le modifiche))", "altro"),
        ("dlgs-2001-1/all-1", "((ALLEGATO ABROGATO DAL D.LGS. 5))", "abrogazione_soppressione"),
        ("dlgs-2001-1/art-3", "((COMMA MODIFICATO DAL D.LGS. 5))", "modifica"),
    ],
)
def test_r3b_classe_modifica(tmp_path, fine, testo, classe):
    d = costruisci(
        tmp_path,
        atti=[atto("dl-2003-1")],
        ints=[iv("dl-2003-1/art-1", 0, "2003-01-01", "")],
        novs=[nov("legge-2003-9", fine, "2003-02-01", testo)],
    )
    esegui32(tmp_path, d, ["r3", "r3b"])
    N = leggi(tmp_path, "archi_novella")[0]
    assert N["tipo_ricavato"] == classe and N["tipo"] == "insertion"
    d2 = costruisci(
        tmp_path / "x",
        atti=[atto("dl-2003-1")],
        ints=[iv("dl-2003-1/art-1", 0, "2003-01-01", "")],
        novs=[nov("legge-2003-9", fine, "2003-02-01", testo)],
    )
    prima = esegui32(tmp_path / "x", d2, ["r3"])
    N1 = leggi(tmp_path / "x", "archi_novella")[0]
    assert ("R3b" in N["regole_v31"].split(SEP)) == (N1["tipo_ricavato"] != classe) and prima["correggi"]["regole"][
        "r3b"
    ] == 0


def test_r8_novelle_della_fonte(tmp_path):
    p = "dlgs-2001-1/art-1"
    ints = [
        iv(p, 0, "2001-01-01", "2001-01-31", imp="a"),
        iv(p, 1, "2001-02-01", "", imp="b"),
        iv(p + "/co-1", 0, "2001-01-01", "2001-02-28", imp="c"),
        iv(p + "/co-1", 1, "2001-03-01", "", imp="d"),
    ]
    novs = [
        nov("legge-2001-9", p, "2001-02-01", ric="false", metodo=""),
        nov("legge-2001-9", p, "2001-03-01", ric="false", metodo=""),
        nov("legge-2001-9", p, "2001-04-01", ric="false", metodo=""),
        nov("legge-2001-9", "dlgs-2001-1", "2001-05-01", ric="false", metodo=""),
        nov("legge-2001-9", "dlgs-2001-1/all-9", "2001-05-01", ric="false", metodo=""),
        nov("legge-2001-9", p, "2001-04-01"),
    ]
    d = costruisci(tmp_path, atti=[atto("dlgs-2001-1")], ints=ints, novs=novs)
    m = esegui32(tmp_path, d, ["r8"])
    N = leggi(tmp_path, "archi_novella")
    assert [x["flag"] for x in N] == ["", "", "novella_senza_cambiamento", "novella_senza_cambiamento", "", ""]
    assert (N[2]["ricavato"], N[2]["regole_v31"], N[3]["regole_v31"]) == ("false", "R8", "R8")
    assert "ricavato_fonte" not in N[0]
    assert [x["ricavato"] for x in N] == [r[8] for r in novs]
    c = m["correggi"]["contatori"]
    assert (
        c["V32_R8_novelle_senza_cambiamento"] == 2
        and c["V32_R8_fonte_non_determinabili"] == 1
        and c["V32_R8_fonte_con_cambiamento"] == 2
    )
    assert (
        m["conteggi"]["NOVELLA_senza_cambiamento"] == 2
        and m["conteggi"]["NOVELLA_senza_cambiamento_entro_15_giorni"] == 2
    )
    assert m["correggi"]["verifica_uscita"]["r8_flag"] == 2


def test_r8_dopo_la_fusione_r4(tmp_path):
    p = "dlgs-2001-1/art-1"
    ints = [iv(p, 0, "2001-01-01", "2001-01-31", imp="a"), iv(p, 1, "2001-02-01", "", imp="a")]
    d = costruisci(
        tmp_path,
        atti=[atto("dlgs-2001-1")],
        ints=ints,
        novs=[nov("legge-2001-9", p, "2001-02-01", ric="false", metodo="")],
    )
    m = esegui32(tmp_path, d, ["r4", "r8"])
    assert (
        leggi(tmp_path, "archi_novella")[0]["flag"] == "novella_senza_cambiamento"
        and m["conteggi"]["NOVELLA_senza_cambiamento"] == 1
    )


def test_regole_v32_spente_config_v32_uguale_a_config_v31(tmp_path):
    a = "dl-2008-107"
    ints = [
        iv(a + "/art-5", 0, "2008-06-17", "2008-08-16", rub="R", imp="r"),
        iv(a + "/art-5", 1, "2008-08-17", "", imp="v"),
        iv(a + "/art-5/co-1", 0, "2008-06-17", "2008-08-16", testo="x"),
        iv(a + "/art-5/co-1", 1, "2008-08-17", "", testo="DECRETO DECADUTO"),
        iv(
            a + "/all-1/par-1",
            0,
            "2008-06-17",
            "2008-06-17",
            stato="sostituito_stesso_giorno",
            imp="h",
            testo="t",
            flag=Z1F,
        ),
        iv(a + "/all-2/par-1", 0, "2008-06-17", "", imp="h", testo="t"),
    ]
    novs = [
        nov(
            "legge-2008-1",
            a + "/art-5",
            "2008-09-01",
            "((COMMA AGGIORNATO, vedi le modifiche))",
            ric="false",
            metodo="",
        )
    ]
    v31 = costruisci(tmp_path / "a", atti=[atto(a)], ints=ints, novs=novs)
    v32 = costruisci(tmp_path / "b", atti=[atto(a)], ints=ints, novs=novs)
    esegui32(tmp_path / "a", v31, ["r1", "r3", "r4"], espr=ESPR31, nuove=False)
    esegui32(tmp_path / "b", v32, ["r1", "r3", "r4"])
    for nome in sorted(os.listdir(str(tmp_path / "a" / "out"))):
        if nome.endswith(".csv"):
            assert sha(str(tmp_path / "a" / "out" / nome)) == sha(str(tmp_path / "b" / "out" / nome)), nome
    esegui32(tmp_path / "b", v32, ["r0", "r1", "r1b", "r3", "r3b", "r4", "r8"], out="out2")
    assert sha(str(tmp_path / "a" / "out" / "nodi_intervallo.csv")) != sha(
        str(tmp_path / "b" / "out2" / "nodi_intervallo.csv")
    )


@pytest.mark.parametrize(
    "testi,stato",
    [
        (["Il primo comma", "DECRETO DECADUTO"], "vigente"),
        (["", "DECRETO DECADUTO"], "decaduto"),
        (["DECREDO DECADUTO", "x"], "vigente"),
        (["DECRETO DECADUTO", "testo vero"], "decaduto"),
    ],
)
def test_r1b_primo_testo_dei_discendenti(tmp_path, testi, stato):
    a = "dl-2010-1"
    ints = [iv(a + "/art-1", 0, "2010-01-01", "", imp="v")] + [
        iv(a + "/art-1/co-%d" % (i + 1), 0, "2010-01-01", "", testo=t) for i, t in enumerate(testi)
    ]
    d = costruisci(tmp_path, atti=[atto(a)], ints=ints)
    esegui32(tmp_path, d, ["r1", "r1b"])
    assert {r["id"]: r for r in leggi(tmp_path, "nodi_intervallo")}[a + "/art-1@2010-01-01#0"]["stato"] == stato


def test_r1_senza_r1b_atto_solo_r1(tmp_path):
    a = "dl-2010-2"
    d = costruisci(tmp_path, atti=[atto(a)], ints=[iv(a + "/art-1", 0, "2010-01-01", "", testo="DECRETO DECADUTO")])
    esegui32(tmp_path, d, ["r1", "r1b"])
    assert {x["id"]: x for x in leggi(tmp_path, "nodi_atto")}[a]["regole_v31"] == "R1"


def test_r7_non_e_una_chiave_di_correggi(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("regole:\n  espressioni: %s\n" % ESPR32 + "".join("  %s: 1\n" % r for r in C.REGOLE) + "  r7: 0\n")
    with pytest.raises(SystemExit, match="r7"):
        C.leggi_regole(str(cfg), {})
