"""Tests for `ricerca_normattiva.correggi`, `ricerca_normattiva.checks`."""

import csv
import hashlib
import json
import os

import pytest

from ricerca_normattiva import correggi as C

RADICE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ESPR = os.path.join(RADICE, "configs", "corrections.yaml")
SEP = "\x1f"
ATTO_H = [
    "id:ID",
    ":LABEL",
    "codice",
    "stato_vigenza",
    "data_abrogazione",
    "abrogato_da",
    "n_versioni:long",
    "verde_storico:boolean",
    "letto:boolean",
    "osservato_fino_al",
    "id_canonico",
    "disambiguato:boolean",
    "data_abrogazione_ricavata",
    "abrogato_da_ricavato",
    "regola_data_ricavata",
    "abrogazioni_successive:string[]",
    "lettura",
    "abrogante_conversione",
    "abrogante_da_conversione:boolean",
    "regola_abrogante_conversione",
    "data_abrogazione_ricavata_fonte",
    "motivo_data_ricavata",
    "ricavato:boolean",
    "stato_vigenza_ricavato",
    "data_stato_ricavato",
    "regola_stato_ricavato",
    "abrogato_da_corretto",
    "abrogato_da_ricavato_corretto",
    "regola_abrogato_da_corretto",
    "data_conferma_abrogazione:date",
]
INT_H = [
    "id:ID",
    ":LABEL",
    "partizione",
    "dal:date",
    "al:date",
    "stato",
    "flag:string[]",
    "rubrica",
    "testo",
    "impronta",
    "dopo_non_letto:boolean",
    "motivo_fine",
    "dal_ricavato:date",
    "regola_dal_ricavato",
    "ricavato:boolean",
    "anno_atto:int",
    "regola_anno_atto",
]
NOV_H = [
    ":START_ID",
    ":END_ID",
    ":TYPE",
    "dal:date",
    "tipo",
    "disposto",
    "metodo_atti",
    "testo",
    "ricavato:boolean",
    "finestra",
    "flag:string[]",
]
CITA_H = [
    ":START_ID",
    ":END_ID",
    ":TYPE",
    "livello",
    "stato",
    "riferimento",
    "forma",
    "dal:date",
    "al:date",
    "assegnazione",
    "candidati:string[]",
    "origine",
    "motivo_da_atto",
    "origine_testo",
    "regola_destinazione",
    "causa_non_risolta",
    "nel_catalogo",
    "interna:boolean",
    "destinazione_fonte",
    "candidato_tipo_diverso",
]
EV_H = [
    "id:ID",
    ":LABEL",
    "atto",
    "data:date",
    "originale:boolean",
    "data_fonte",
    "flag:string[]",
    "data_ricavata:date",
    "regola_data_ricavata",
    "ricavato:boolean",
    "anno_atto:int",
    "regola_anno_atto",
    "non_prima_del:date",
]
ARC3 = [":START_ID", ":END_ID", ":TYPE"]
MOD_H = [":START_ID", ":END_ID", ":TYPE", "n:long", "tipi:string[]", "disposto:string[]", "frammenti:string[]"]


def atto(i, **kw):
    r = {h.split(":")[0]: "" for h in ATTO_H}
    r.update({"id": i, ":LABEL": "Atto", "id_canonico": i, "letto": "true", "lettura": "letta"})
    r.update(kw)
    return [r[h.split(":")[0] if not h.startswith(":") else h] for h in ATTO_H]


def iv(pid, k, dal, al, stato="vigente", imp="i", testo="", rub="", flag="", mf=""):
    return [
        "%s@%s#%d" % (pid, dal, k),
        "Intervallo",
        pid,
        dal,
        al,
        stato,
        flag,
        rub,
        testo,
        imp,
        "false",
        mf,
        "",
        "",
        "false",
        "",
        "",
    ]


def nov(s, e, dal, testo="((x))", ric="true", fl="", metodo="evento_precedente_2000-01-01"):
    return [s, e, "NOVELLA", dal, "insertion", "", metodo, testo, ric, "entro_15_giorni", fl]


def cita(s, e, stato, dal, ori, forma="", dfonte="", reg="", causa=""):
    return [
        s,
        e,
        "CITA",
        "articolo",
        stato,
        "",
        forma,
        dal,
        "",
        "unico",
        "",
        ori,
        "",
        "",
        reg,
        causa,
        "",
        "false",
        dfonte,
        "",
    ]


def scrivi(d, nome, header, righe):
    with open(os.path.join(d, nome + ".csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(righe)


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def costruisci(tmp, atti=(), ints=(), novs=(), cits=(), evs=(), caus=(), mods=()):
    d = str(tmp / "in")
    os.makedirs(d)
    scrivi(d, "nodi_atto", ATTO_H, atti)
    scrivi(d, "nodi_intervallo", INT_H, ints)
    scrivi(d, "archi_ha_intervallo", ARC3, [[r[2], r[0], "HA_INTERVALLO"] for r in ints])
    segue = []
    for a, b in zip(ints, ints[1:]):
        if a[2] == b[2]:
            segue.append([a[0], b[0], "SEGUE"])
    scrivi(d, "archi_segue", ARC3, segue)
    scrivi(d, "archi_novella", NOV_H, novs)
    scrivi(d, "archi_cita", CITA_H, cits)
    scrivi(d, "nodi_evento", EV_H, evs)
    scrivi(d, "archi_causato_da", ARC3, caus)
    scrivi(d, "archi_modifica", MOD_H, mods)
    conteggi = {
        "Intervallo": len(ints),
        "HA_INTERVALLO": len(ints),
        "SEGUE": len(segue),
        "NOVELLA": len(novs),
        "MODIFICA": len(mods),
        "NOVELLA_senza_cambiamento": 0,
    }
    for r in novs:
        fin = r[9] or "nessuna"
        conteggi["NOVELLA_finestra_" + fin] = conteggi.get("NOVELLA_finestra_" + fin, 0) + 1
    per_stato = {}
    for r in cits:
        per_stato[r[4]] = per_stato.get(r[4], 0) + 1
        if r[15]:
            conteggi["CITA_causa_" + r[15]] = conteggi.get("CITA_causa_" + r[15], 0) + 1
    nomi = sorted(x for x in os.listdir(d))
    json.dump(
        {"csv": {n: sha(os.path.join(d, n)) for n in nomi}, "conteggi": conteggi, "citazioni_per_stato": per_stato},
        open(os.path.join(d, "MANIFEST.json"), "w"),
    )
    return d


def esegui(tmp, d, regole, catalogo=""):
    cfg = str(tmp / "c.yaml")
    r = dict(r1=0, r2=0, r3=0, r4=0, r5=0, r6=0)
    r.update({k: 1 for k in regole})
    open(cfg, "w").write("regole:\n  espressioni: %s\n" % ESPR + "".join("  %s: %s\n" % kv for kv in r.items()))
    return C.esegui(d, str(tmp / "out"), cfg, ambiente={}, catalogo=catalogo)


def leggi(tmp, nome):
    with open(str(tmp / "out" / (nome + ".csv")), encoding="utf-8", newline="") as f:
        rd = csv.reader(f)
        h = [c.split(":")[0] if not c.startswith(":") else c for c in next(rd)]
        return [dict(zip(h, r)) for r in rd]


def test_r1_decaduto_intervalli_e_atti(tmp_path):
    DEC = "((DECRETO DECADUTO))"
    ints = [
        iv("dl-2000-1/pre-1", 0, "2000-01-01", "", testo="Visto"),
        iv("dl-2000-1/art-1", 0, "2000-01-01", "", testo=DEC),
        iv("dl-2000-2/art-1", 0, "2000-01-01", "", testo="((DECRETO DECADUTO; I SUOI EFFETTI SONO STATI FATTI SALVI))"),
        iv("dl-2000-2/art-2", 0, "2000-01-01", "", testo="testo vero"),
        iv("dl-2000-3/art-1", 0, "2000-01-01", "", testo=DEC),
        iv("dl-2000-4/art-1", 0, "2000-01-01", "", testo="((DECREDO DECADUTO))"),
    ]
    atti = [
        atto("dl-2000-1"),
        atto("dl-2000-2"),
        atto("dl-2000-3", stato_vigenza_ricavato="abrogato"),
        atto("dl-2000-4"),
    ]
    d = costruisci(tmp_path, atti=atti, ints=ints)
    m = esegui(tmp_path, d, ["r1"])
    I = {r["id"]: r for r in leggi(tmp_path, "nodi_intervallo")}
    r = I["dl-2000-1/art-1@2000-01-01#0"]
    assert (
        r["stato"] == "decaduto"
        and r["stato_fonte"] == "vigente"
        and "decaduto_da_testo" in r["flag"].split(SEP)
        and r["ricavato"] == "true"
    )
    assert I["dl-2000-1/pre-1@2000-01-01#0"]["stato"] == "vigente"
    assert I["dl-2000-4/art-1@2000-01-01#0"]["stato"] == "vigente"
    A = {r["id"]: r for r in leggi(tmp_path, "nodi_atto")}
    assert (
        A["dl-2000-1"]["stato_vigenza_ricavato"] == "decaduto"
        and A["dl-2000-1"]["regola_stato_ricavato"] == "decaduto_da_testo"
    )
    assert A["dl-2000-1"]["data_stato_ricavato"] == "2000-01-01" and A["dl-2000-1"]["ricavato"] == "true"
    assert A["dl-2000-2"]["stato_vigenza_ricavato"] == ""
    assert (
        A["dl-2000-3"]["stato_vigenza_ricavato"] == "abrogato"
        and A["dl-2000-3"]["conflitto_decaduto_abrogato"] == "true"
    )
    c = m["correggi"]["contatori"]
    assert (
        c["V31_R1_intervalli"] == 3
        and c["V31_R1_atti_interamente_decaduti"] == 2
        and c["V31_R1_atti_stato_ricavato_decaduto"] == 1
    )


def test_r4_fusione_id_segue_e_novelle(tmp_path):
    p = "dlgs-2001-1/art-1"
    ints = [
        iv(p, 0, "2001-01-01", "2001-01-31", imp="a"),
        iv(p, 1, "2001-02-01", "2001-02-28", imp="a", flag="x"),
        iv(p, 2, "2001-03-01", "2001-03-31", imp="a", flag="y"),
        iv(p, 3, "2001-04-01", "", imp="b"),
        iv(p, 4, "2001-05-01", "", imp="b", stato="abrogato"),
    ]
    ints += [
        iv("dlgs-2001-1/art-2", 0, "2001-01-01", "2001-01-10", imp="c"),
        iv("dlgs-2001-1/art-2", 1, "2001-02-01", "", imp="c"),
    ]
    novs = [
        nov("legge-2001-9", p, "2001-02-01"),
        nov("legge-2001-9", p, "2001-04-01"),
        nov("legge-2001-9", p, "2001-03-01", ric="false"),
        nov("legge-2001-9", "dlgs-2001-1", "2001-03-01"),
        nov("legge-2001-9", "dlgs-2001-1/art-2", "2001-02-01"),
    ]
    d = costruisci(tmp_path, atti=[atto("dlgs-2001-1")], ints=ints, novs=novs)
    m = esegui(tmp_path, d, ["r4"])
    I = leggi(tmp_path, "nodi_intervallo")
    assert [r["id"] for r in I if r["partizione"] == p] == [
        p + "@2001-01-01#0",
        p + "@2001-04-01#1",
        p + "@2001-05-01#2",
    ]
    f = I[0]
    assert (
        f["al"] == "2001-03-31"
        and f["dal_fonti"].split(SEP) == ["2001-01-01", "2001-02-01", "2001-03-01"]
        and f["flag"].split(SEP) == ["x", "y"]
        and f["ricavato"] == "true"
    )
    assert f["regole_v31"] == "R4" and I[1]["dal_fonti"] == ""
    assert [r["id"] for r in I if r["partizione"].endswith("art-2")] == [
        "dlgs-2001-1/art-2@2001-01-01#0",
        "dlgs-2001-1/art-2@2001-02-01#1",
    ]
    assert [(r[":START_ID"], r[":END_ID"]) for r in leggi(tmp_path, "archi_segue")] == [
        (p + "@2001-01-01#0", p + "@2001-04-01#1"),
        (p + "@2001-04-01#1", p + "@2001-05-01#2"),
        ("dlgs-2001-1/art-2@2001-01-01#0", "dlgs-2001-1/art-2@2001-02-01#1"),
    ]
    assert len(leggi(tmp_path, "archi_ha_intervallo")) == len(I) == 5
    N = leggi(tmp_path, "archi_novella")
    assert N[0]["flag"] == "novella_senza_cambiamento" and N[1]["flag"] == ""
    assert N[2]["flag"] == "" and N[3]["flag"] == "novella_senza_cambiamento"
    assert N[4]["flag"] == ""
    c = m["correggi"]["contatori"]
    assert c["V31_R4_novelle_con_inizio_fuso"] == 2
    assert c["V31_R4_coppie"] == 2 and c["V31_R4_coppie_con_buco_non_fuse"] == 1 and c["V31_R4_corse"] == 1
    assert "V31_R4_coppie" not in m["conteggi"] and m["correggi"]["contatori"]["V31_R4_coppie"] == 2
    assert (
        m["conteggi"]["NOVELLA_senza_cambiamento"] == 2
        and m["conteggi"]["NOVELLA_senza_cambiamento_entro_15_giorni"] == 2
        and m["conteggi"]["NOVELLA_senza_cambiamento_corpo"] == 2
    )
    assert (
        m["conteggi"]["Intervallo"] == 5
        and m["conteggi"]["SEGUE"] == 3
        and m["correggi"]["verifica_uscita"].get("coppie_consecutive_identiche", 0) == 0
    )
    assert m["correggi"]["verifica_uscita"]["coppie_con_buco"] == 1


def test_r2_motivi(tmp_path):
    a = "dl-2002-5"
    ints = [iv(a + "/art-1", 0, "2002-01-10", "", testo="x")]
    evs = [
        ["%s#ev0" % a, "Evento", a, "2002-01-10", "true", "", "", "", "", "false", "", "", ""],
        ["%s#ev1" % a, "Evento", a, "2002-03-01", "false", "", "", "", "", "false", "", "", ""],
    ]
    novs = [
        nov(a, a + "/art-1", "2002-01-10", "((1))", "false", metodo=""),
        nov(a, a + "/art-1", "2002-03-05", "((2))", "false", metodo=""),
        nov(a, a + "/art-1", "2002-01-05", "((SENTENZA CORTE COSTITUZIONALE 1))", "false", metodo=""),
        nov(a, a + "/art-1", "2002-02-01", "((DECRETO DECADUTO))", "false", metodo=""),
        nov("legge-2002-1", a + "/art-1", "2002-03-05", "((3))"),
    ]
    mods = [[a, a, "MODIFICA", "1", "insertion", "", ""], [a, "legge-2002-1", "MODIFICA", "2", "insertion", "", ""]]
    d = costruisci(tmp_path, atti=[atto(a)], ints=ints, novs=novs, evs=evs, mods=mods)
    m = esegui(tmp_path, d, ["r2"])
    assert [(r[":START_ID"], r[":END_ID"]) for r in leggi(tmp_path, "archi_modifica")] == [(a, "legge-2002-1")]
    assert (
        m["correggi"]["contatori"]["V31_R2_modifica_auto_rimosse"] == 1
        and m["conteggi"]["MODIFICA"] == 1
        and m["correggi"]["conteggi_esporta_superati"]["MODIFICA"] == 2
    )
    assert json.load(open(str(tmp_path / "out" / "AUDIT_correggi.json")))["R2_modifica_auto_rimosse"][0][:2] == [a, a]
    N = leggi(tmp_path, "archi_novella")
    assert [r["motivo_auto_modifica"] for r in N] == [
        "pubblicazione_originale",
        "senza_href",
        "nota_corte_costituzionale",
        "nota_decadenza",
        "",
    ]
    assert all("auto_modifica" in r["flag"] for r in N[:4]) and N[4]["flag"] == "" and N[0]["regole_v31"] == "R2"
    d2 = costruisci(
        tmp_path / "x",
        atti=[atto("dl-2002-6")],
        ints=[iv("dl-2002-6/art-1", 0, "2002-01-10", "", testo="x")],
        novs=[nov("dl-2002-6", "dl-2002-6/art-1", "2003-01-01", "((9))", "false", metodo="")],
    )
    assert (
        C.esegui(d2, str(tmp_path / "x" / "o"), str(tmp_path / "c.yaml"), ambiente={})["correggi"]["contatori"][
            "V31_R2_altro"
        ]
        == 1
    )


@pytest.mark.parametrize(
    "testo,classe",
    [
        ("((PROVVEDIMENTO ABROGATO DAL D.P.R. 13 DICEMBRE 2010, N. 248))", "abrogazione_soppressione"),
        ("((ARTICOLO ABROGATO DAL D.L. 1, CONVERTITO CON MODIFICAZIONI DALLA L. 2))", "abrogazione_soppressione"),
        ("((ARTICOLO SOSTITUITO DAL D.LGS. 5))", "sostituzione"),
        ("((COMMA MODIFICATO DAL D.LGS. 5))", "modifica"),
        ("((RIPRISTINATO COME MODIFICATO DALLA L. 5))", "altro"),
        ("((SENTENZA CORTE COSTITUZIONALE 5))", "corte_costituzionale"),
        ("((DECRETO DECADUTO))", "decadenza"),
        ("((FORMATO GRAFICO NON ESTRAIBILE))", "formato_grafico"),
        ("((1. All'articolo 6 e' sostituito il comma 1))", "inserimento"),
        ("((41))", "altro"),
        ("((...))", "altro"),
    ],
)
def test_r3_classi(tmp_path, testo, classe):
    d = costruisci(
        tmp_path,
        atti=[atto("dl-2003-1")],
        ints=[iv("dl-2003-1/art-1", 0, "2003-01-01", "")],
        novs=[nov("legge-2003-9", "dl-2003-1/art-1", "2003-02-01", testo)],
    )
    esegui(tmp_path, d, ["r3"])
    N = leggi(tmp_path, "archi_novella")
    assert N[0]["tipo_ricavato"] == classe and N[0]["tipo"] == "insertion" and N[0]["regole_v31"] == "R3"


def test_r5_atto_citato_nella_nota(tmp_path):
    a = "dlgs-2004-1"
    ev = lambda k, d: ["%s#ev%d" % (a, k), "Evento", a, d, "false", "", "", "", "", "false", "", "", ""]
    evs = [ev(0, "2004-05-01"), ev(1, "2004-05-03"), ev(2, "2004-04-01")]
    caus = [
        [a + "#ev0", "dpr-2004-77", "CAUSATO_DA"],
        [a + "#ev1", "legge-2004-5", "CAUSATO_DA"],
        [a + "#ev2", "dpr-2004-77", "CAUSATO_DA"],
    ]
    atti = [atto(a), atto("dpr-2004-77"), atto("legge-2004-5"), atto("legge-2004-8")]
    nota = "((PROVVEDIMENTO ABROGATO DAL D.P.R. 13 DICEMBRE 2004, N. 77))"
    novs = [
        nov("legge-2004-5", a + "/art-1", "2004-05-06", nota),
        nov("dpr-2004-77", a + "/art-1", "2004-05-06", nota),
        nov(
            "legge-2004-8",
            a + "/art-1",
            "2004-05-06",
            "((ABROGATO DAL D.P.R. 13 DICEMBRE 2004, N. 77 E DALLA L. 1 MARZO 2004, N. 5))",
        ),
        nov("legge-2004-8", a + "/art-1", "2004-04-02", nota, ric="false"),
        nov("legge-2004-8", a + "/art-1", "2004-06-30", nota),
    ]
    ints = [iv(a + "/art-1", 0, "2004-01-01", "")]
    d = costruisci(tmp_path, atti=atti, ints=ints, novs=novs, evs=evs, caus=caus)
    m = esegui(tmp_path, d, ["r5"])
    N = leggi(tmp_path, "archi_novella")
    assert (N[0][":START_ID"], N[0]["atto_fonte"], N[0]["regola"], N[0]["regole_v31"]) == (
        "dpr-2004-77",
        "legge-2004-5",
        "atto_citato_nel_testo",
        "R5",
    )
    assert (
        N[1][":START_ID"] == "dpr-2004-77"
        and N[1]["regola"] == "atto_citato_conferma_prossimita"
        and N[1]["atto_fonte"] == ""
    )
    assert N[2][":START_ID"] == "legge-2004-8" and N[2]["regola"] == "atto_citato_ambiguo"
    assert N[3]["regola"] == "" and N[4]["regola"] == "prossimita_evento_precedente"
    assert m["correggi"]["contatori"]["V31_R5_atti_cambiati"] == 1


def test_r6_anacronismo_e_codice_civile(tmp_path):
    cat = tmp_path / "cat.tsv"
    cat.write_text(
        "codice\tc1\tc2\tc3\tc4\tc5\tc6\tc7\tc8\tdata_atto\n"
        + "".join(
            "%s\t" % c + "x\t" * 8 + "%s\n" % dt
            for c, dt in (("K1", "20100101"), ("K2", "19420316"), ("K3", "19810103"), ("K4", "18650625"))
        ),
        encoding="utf-8",
    )
    atti = [
        atto("legge-2010-1", codice="K1"),
        atto("rd-1942-262", codice="K2"),
        atto("legge-1881-133", codice="K3"),
        atto("rd-1865-2358", codice="K4"),
        atto("legge-2020-5"),
        atto("dl-1990-1"),
    ]
    p = "dl-1990-1/art-1"
    cits = [
        cita(p, "legge-2010-1/art-3", "risolta", "1999-01-01", "testo"),
        cita(p, "legge-2010-1/art-3", "risolta", "1999-01-01", "nota"),
        cita(p, "legge-2010-1", "risolta", "2010-01-01", "testo"),
        cita(p, "legge-2020-5", "risolta", "2019-12-31", "preambolo"),
        cita(p, "legge-2020-5", "risolta", "2020-01-01", "testo"),
        cita(p, "legge-1881-133", "risolta", "1900-01-01", "testo"),
        cita(p, "rd-1942-262/art-1453", "risolta", "1940-01-01", "testo", forma="art. 1453 codice civile"),
        cita(p, "rd-1942-262", "risolta", "1865-04-18", "testo", forma="codice civile"),
        cita(p, "legge-2010-1", "ripiego_articolo", "1999-01-01", "testo"),
        cita(p, "legge-2010-1", "non_risolta", "1999-01-01", "testo"),
        cita(p, "legge-2010-1/art-9", "risolta", "1999-01-01", "testo", causa="atto_non_letto"),
    ]
    d = costruisci(tmp_path, atti=atti, ints=[iv(p, 0, "1990-01-01", "")], cits=cits)
    m = esegui(tmp_path, d, ["r6"], catalogo=str(cat))
    X = leggi(tmp_path, "archi_cita")
    a = X[0]
    assert (
        a["stato"],
        a["stato_fonte"],
        a["causa_non_risolta"],
        a["destinazione_fonte"],
        a[":END_ID"],
        a["ricavato"],
    ) == ("anacronistica", "risolta", "citazione_anacronistica", "", "legge-2010-1/art-3", "true")
    assert (
        a["causa_non_risolta_fonte"] == ""
        and X[10]["causa_non_risolta"] == "citazione_anacronistica"
        and X[10]["causa_non_risolta_fonte"] == "atto_non_letto"
    )
    assert (
        X[1]["stato"] == "risolta"
        and X[2]["stato"] == "risolta"
        and X[3]["stato"] == "anacronistica"
        and X[4]["stato"] == "risolta"
        and X[5]["stato"] == "risolta"
    )
    cc = X[6]
    assert (cc["stato"], cc[":END_ID"], cc["destinazione_fonte"], cc["regola_destinazione"]) == (
        "risolta",
        "rd-1865-2358",
        "rd-1942-262/art-1453",
        "codice_civile_1865",
    )
    assert cc["livello"] == "atto"
    pre = X[7]
    assert (pre["stato"], pre[":END_ID"], pre["regola_destinazione"]) == ("anacronistica", "rd-1942-262", "anacronismo")
    assert pre["destinazione_fonte"] == ""
    assert (
        X[8]["stato"] == "anacronistica"
        and X[8]["stato_fonte"] == "ripiego_articolo"
        and X[9]["stato"] == "non_risolta"
    )
    A = {r["id"]: r for r in leggi(tmp_path, "nodi_atto")}
    assert (
        A["legge-2010-1"]["data_atto"] == "2010-01-01"
        and A["legge-1881-133"]["data_atto"] == ""
        and A["legge-2020-5"]["data_atto"] == ""
    )
    c = m["correggi"]["contatori"]
    assert (
        m["conteggi"]["CITA_causa_citazione_anacronistica"] == 5
        and m["conteggi"]["CITA_causa_atto_non_letto"] == 0
        and m["citazioni_per_stato"]["anacronistica"] == 5
    )
    assert m["conteggi"]["CITA_tipo_da_catalogo_data_scritta"] == 1
    assert (
        c["V31_R6_anacronistiche"] == 5
        and c["V31_R6_anacronistiche_codice_civile_prima_del_1865"] == 1
        and c["V31_R6_codice_civile_1865"] == 1
        and m["correggi"]["verifica_uscita"].get("cita_risolte_verso_il_futuro", 0) == 0
    )


def test_tutte_le_regole_accese_non_alterano_i_file_non_toccati(tmp_path):
    d = costruisci(tmp_path, atti=[atto("a-2000-1")], ints=[iv("a-2000-1/art-1", 0, "2000-01-01", "")])
    cat = tmp_path / "cat.tsv"
    cat.write_text("codice\tx\n", encoding="utf-8")
    m = esegui(tmp_path, d, ["r1", "r2", "r3", "r4", "r5", "r6"], catalogo=str(cat))
    for n in ("nodi_evento.csv", "archi_causato_da.csv"):
        assert sha(os.path.join(d, n)) == sha(str(tmp_path / "out" / n))
    assert m["conteggi"]["Intervallo"] == 1
    for n in ("nodi_evento.csv", "archi_causato_da.csv"):
        assert os.stat(str(tmp_path / "out" / n)).st_nlink == 1 and os.stat(os.path.join(d, n)).st_nlink == 1


def test_r5_bordo_finestra_15_contro_16_giorni(tmp_path):
    a = "dlgs-2005-1"
    ev = lambda k, d: ["%s#ev%d" % (a, k), "Evento", a, d, "false", "", "", "", "", "false", "", "", ""]
    evs = [ev(0, "2005-04-21"), ev(1, "2005-04-20")]
    caus = [[a + "#ev0", "dpr-2005-10", "CAUSATO_DA"], [a + "#ev1", "dpr-2005-11", "CAUSATO_DA"]]
    atti = [atto(a), atto("dpr-2005-10"), atto("dpr-2005-11"), atto("legge-2005-1")]
    n10 = "((ABROGATO DAL D.P.R. 13 DICEMBRE 2005, N. 10))"
    n11 = "((ABROGATO DAL D.P.R. 13 DICEMBRE 2005, N. 11))"
    novs = [nov("legge-2005-1", a + "/art-1", "2005-05-06", n10), nov("legge-2005-1", a + "/art-1", "2005-05-06", n11)]
    d = costruisci(tmp_path, atti=atti, ints=[iv(a + "/art-1", 0, "2005-01-01", "")], novs=novs, evs=evs, caus=caus)
    m = esegui(tmp_path, d, ["r5"])
    N = leggi(tmp_path, "archi_novella")
    assert N[0][":START_ID"] == "dpr-2005-10" and N[0]["regola"] == "atto_citato_nel_testo"
    assert (
        N[0]["metodo_atti"] == "atto_citato_nota"
        and N[0]["metodo_atti_fonte"] == "evento_precedente_2000-01-01"
        and N[0]["finestra"] == "entro_15_giorni"
    )
    assert (
        N[1][":START_ID"] == "legge-2005-1"
        and N[1]["regola"] == "prossimita_evento_precedente"
        and N[1]["metodo_atti_fonte"] == ""
    )
    assert m["correggi"]["contatori"]["V31_R5_atti_cambiati"] == 1


def test_ordine_r5_prima_di_r2(tmp_path):
    a = "dlgs-2006-1"
    evs = [["%s#ev0" % a, "Evento", a, "2006-03-01", "false", "", "", "", "", "false", "", "", ""]]
    caus = [[a + "#ev0", "dpr-2006-7", "CAUSATO_DA"]]
    novs = [nov(a, a + "/art-1", "2006-03-05", "((ABROGATO DAL D.P.R. 13 DICEMBRE 2006, N. 7))")]
    d = costruisci(
        tmp_path,
        atti=[atto(a), atto("dpr-2006-7")],
        ints=[iv(a + "/art-1", 0, "2006-01-01", "")],
        novs=novs,
        evs=evs,
        caus=caus,
    )
    m = esegui(tmp_path, d, ["r2", "r5"])
    N = leggi(tmp_path, "archi_novella")
    assert (
        N[0][":START_ID"] == "dpr-2006-7" and N[0]["motivo_auto_modifica"] == "" and "auto_modifica" not in N[0]["flag"]
    )
    assert m["correggi"]["contatori"].get("V31_R2_auto_novelle", 0) == 0


def test_guardie_ordine_dei_k_e_partizioni_contigue(tmp_path):
    p = "dlgs-2007-1/art-1"
    fuori = [iv(p, 1, "2007-01-01", "2007-01-31"), iv(p, 0, "2007-02-01", "")]
    d = costruisci(tmp_path / "a", atti=[atto("dlgs-2007-1")], ints=fuori)
    with pytest.raises(SystemExit, match="non per k"):
        esegui(tmp_path / "a", d, ["r4"])
    sparse = [iv(p, 0, "2007-01-01", ""), iv("dlgs-2007-1/art-2", 0, "2007-01-01", ""), iv(p, 1, "2007-02-01", "")]
    d = costruisci(tmp_path / "b", atti=[atto("dlgs-2007-1")], ints=sparse)
    with pytest.raises(SystemExit, match="non contigua"):
        esegui(tmp_path / "b", d, ["r4"])


def test_classi_senza_auto_modifiche_con_r2(tmp_path):
    from ricerca_normattiva import checks as K

    def grafo(d, mod, aid="legge-2000-1"):
        os.makedirs(str(d), exist_ok=True)
        for nome, h, righe in (
            (
                "nodi_atto",
                ["id:ID", ":LABEL", "codice", "letto:boolean", "id_canonico", "lettura"],
                [
                    [aid, "Atto", "000U0001", "true", aid, "letta"],
                    ["legge-1990-7", "Atto", "", "false", "legge-1990-7", "non_letto"],
                ],
            ),
            ("archi_modifica", [":START_ID", ":END_ID", ":TYPE"], mod),
        ):
            scrivi(str(d), nome, h, righe)

    aid = "legge-2000-1"
    v1 = tmp_path / "v1"
    grafo(v1, [[aid, "legge-1990-7", "MODIFICA"], [aid, aid, "MODIFICA"]])
    v31 = tmp_path / "v31"
    grafo(v31, [[aid, "legge-1990-7", "MODIFICA"]])
    args = ["classi", "--v1", str(v1), "--v2", str(v31), "--out", str(tmp_path / "o.json")]
    assert K.main(args) == 1
    assert (
        K.main(args + ["--senza-auto-modifiche"]) == 0
        and json.load(open(tmp_path / "o.json"))["senza_auto_modifiche"] is True
    )
    altra = tmp_path / "altra"
    grafo(altra, [[aid, "legge-1990-7", "MODIFICA"], [aid, "legge-1990-7", "MODIFICA"]])
    assert (
        K.main(
            ["classi", "--v1", str(v1), "--v2", str(altra), "--out", str(tmp_path / "p.json"), "--senza-auto-modifiche"]
        )
        == 1
    )
