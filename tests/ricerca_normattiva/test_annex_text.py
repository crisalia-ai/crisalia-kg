"""Tests for `ricerca_normattiva.allegati_testo`, `ricerca_normattiva.config_allegati`,
`ricerca_normattiva.grafo_esporta` and other modules.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import csv
import gzip
import json
from xml.sax.saxutils import escape

from ricerca_normattiva import allegati_testo as AT
from ricerca_normattiva import config_allegati as CFG
from ricerca_normattiva import grafo_esporta as GE
from ricerca_normattiva import storicizza as S

NS = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
ATTO = "legge-2000-1"
PAROLE = (
    "alfa beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon "
    "fi chi psi omega "
    "ancora ancora ancora"
)


def _akn(*att):
    a = "".join(
        '<attachment><doc name="%s"><mainBody>%s</mainBody></doc></attachment>' % (escape(n, {'"': "&quot;"}), c)
        for n, c in att
    )
    return ('<akomaNtoso xmlns="%s"><act><attachments>%s</attachments></act></akomaNtoso>' % (NS, a)).encode("utf-8")


def _p(*righe):
    return "".join("<p>%s</p>" % escape(r) for r in righe)


def _nodo(att, nome="Tabella A"):
    r = AT.testi_nodi(_akn(*att), lambda n: S.id_annesso(ATTO, n))
    return r[S.id_annesso(ATTO, nome)]


def _una(nome, corpo):
    return AT.analizza_attachment(_doc(nome, corpo), nome)


def _doc(nome, corpo):
    import xml.etree.ElementTree as ET

    root = ET.fromstring(_akn((nome, corpo)))
    return next(root.iter("{%s}doc" % NS))


def test_testo_leggibile_con_l_intestazione_tolta():
    a = _una("Tabella A", _p("TABELLA A", PAROLE))
    assert a["classe"] == "testo" and a["parole"] == len(PAROLE.split()) and a["testo"].startswith("alfa beta")
    assert "TABELLA" not in a["testo"]


def test_intestazione_tollerante_accenti_e_punteggiatura():
    a = _una("Disciplina dell'attività è", _p("DISCIPLINA DELL ATTIVITA E'.", PAROLE))
    assert a["classe"] == "testo" and a["testo"].startswith("alfa")


def test_norma_breve_prende_testo():
    n = _nodo([("Art. 36", _p("Art. 36", "L'articolo 28 del decreto precedente è abrogato."))], "Art. 36")
    assert (
        n["classe"] == "breve"
        and n["con_testo"] is True
        and "articolo 28" in n["testo"]
        and n["motivo_senza_testo"] == ""
    )


def test_solo_segnaposto_senza_testo_con_motivo_abrogato():
    n = _nodo([("Tabella A", _p("TABELLA A", "((TABELLA ABROGATA DAL D.LGS. 3 MARZO 2012, N. 7))"))])
    assert (n["classe"], n["con_testo"], n["motivo_senza_testo"], n["testo"]) == (
        "solo_segnaposto",
        False,
        "abrogato",
        "",
    )
    n2 = _nodo([("Tabella A", _p("((IL D.LGS. 1 MARZO 2012, N. 7 HA CONFERMATO L'ABROGAZIONE))"))])
    assert n2["motivo_senza_testo"] == "abrogato"


def test_solo_immagine_senza_ocr():
    n = _nodo([("Tabella A", _p("Tabella A") + "<p><img src='x.png'/></p>")])
    assert (n["classe"], n["con_testo"], n["motivo_senza_testo"]) == ("solo_immagine", False, "solo_immagine")
    n2 = _nodo([("Tabella A", _p("((PARTE DI PROVVEDIMENTO IN FORMATO GRAFICO))"))])
    assert n2["motivo_senza_testo"] == "solo_immagine"


def test_avviso_redazionale_del_decreto_decaduto():
    n = _nodo(
        [("Tabella D", _p("DECRETO DECADUTO; I SUOI EFFETTI SONO STATI FATTI SALVI DALLA LEGGE DI CONVERSIONE"))],
        "Tabella D",
    )
    assert (n["classe"], n["con_testo"], n["motivo_senza_testo"]) == ("avviso_redazionale", False, "avviso_redazionale")


def test_rinvio_solo_sotto_la_soglia_e_gazzetta_ufficiale_da_sola_e_testo():
    rinvio = "L'allegato è pubblicato nel supplemento ordinario alla Gazzetta Ufficiale"
    n = _nodo([("Tabella A", _p(rinvio))])
    assert (n["classe"], n["motivo_senza_testo"], n["con_testo"]) == ("rinvio_gu_omissis", "rinvio", False)
    lungo = _una("Tabella A", _p("omissis " + PAROLE + " " + PAROLE))
    assert lungo["classe"] == "testo"
    g = _una("Tabella A", _p("Il testo fu preso dalla Gazzetta Ufficiale " + PAROLE))
    assert g["classe"] == "testo"


def test_vuoto_e_apparato():
    assert _una("Tabella A", _p("TABELLA A"))["classe"] == "vuoto"
    a = _una(
        "Tabella A",
        _p("----------", PAROLE, "----------", "AGGIORNAMENTO (1)", "testo dell'apparato che non conta " + PAROLE),
    )
    assert a["classe"] == "testo" and a["parole"] == len(PAROLE.split()) and "apparato" not in a["testo"]
    assert _una("Tabella A", _p(PAROLE + " ((1))"))["parole"] == len(PAROLE.split())


def test_tipi_tabella_articolato_elenco():
    cella = "".join("<tr><td>%s</td></tr>" % escape(w) for w in PAROLE.split())
    assert _una("Tabella A", "<table>%s</table>" % cella)["tipo"] == "tabella"
    art = _una("Atto", _p("Art. 1.", PAROLE, "Art. 2.", PAROLE))
    assert art["tipo"] == "articolato"
    elenco = _una(
        "Atto",
        _p(
            "1. alfa beta gamma delta epsilon",
            "2. zeta eta theta iota kappa",
            "3. lambda mu nu xi omicron",
            "4. pi rho sigma tau upsilon",
        ),
    )
    assert elenco["tipo"] == "elenco"
    assert _una("Atto", _p("Art. 58, L.n. 219/1981", PAROLE, "Art. 59, L.n. 219/1981", PAROLE))["tipo"] == "testo"


def test_nodo_con_piu_attachment_testo_dei_residui_e_conteggi():
    n = _nodo(
        [
            ("Accordo-art. 1", _p("Accordo - art. 1", PAROLE)),
            ("Accordo-art. 2", _p("Accordo - art. 2", "Norma breve qui.")),
        ],
        "Accordo",
    )
    assert n["n_attachment"] == 2 and n["n_leggibili"] == 1 and n["con_testo"] is True and n["classe"] == "leggibile"
    assert n["testo"].startswith("alfa beta") and n["testo"].endswith("Norma breve qui.")


def test_priorita_fra_le_classi_non_leggibili_di_un_nodo():
    seg = "((ARTICOLO ABROGATO DAL D.LGS. 3 MARZO 2012, N. 7))"
    n = _nodo([("Tab-art. 1", _p("Tab - art. 1", seg)), ("Tab-art. 2", _p("Tab - art. 2"))], "Tab")
    assert n["classe"] == "solo_segnaposto"
    n = _nodo(
        [("Tab-art. 1", _p("Tab - art. 1", "Questa norma e' breve.")), ("Tab-art. 2", _p("Tab - art. 2", seg))], "Tab"
    )
    assert n["classe"] == "breve" and n["con_testo"] is True


def test_le_soglie_vengono_dalla_configurazione():
    cfg = CFG.carica()
    assert (
        cfg["allegati_testo"]["soglia_leggibile_parole"] == 20 and cfg["allegati_testo"]["soglia_rinvio_parole"] == 40
    )
    d = _doc("Tabella A", _p("alfa beta gamma delta epsilon zeta"))
    assert AT.analizza_attachment(d, "Tabella A")["classe"] == "breve"
    bassa = {
        "date_annessi": cfg["date_annessi"],
        "allegati_testo": dict(cfg["allegati_testo"], soglia_leggibile_parole=5),
    }
    assert AT.analizza_attachment(d, "Tabella A", bassa)["classe"] == "testo"


def test_parole_hanno_almeno_due_lettere():
    assert AT.parole("a 12 bc d_e ñó x-y") == ["bc", "ñó"]


C = ATTO + "/all-1"


def _scrivi(tmp_path, versioni):
    L = tmp_path / "lavoro" / "PLE_2000_000U0001"
    (L / "stor").mkdir(parents=True)
    (L / "akn").mkdir()
    (L / "registro.yaml").write_text(
        json.dumps({"atti": [{"estremi": {"tipo": "legge", "data": "2000-01-01", "numero": "1"}}]})
    )
    ver = []
    for j, (ini, R, nomi, akn) in enumerate(versioni):
        ver.append({"V": j, "inizio": ini, "R": R})
        rec = {
            "j": j,
            "V": j,
            "inizio": S.iso(ini),
            "R": S.iso(R),
            "data_espressione": "2000-01-05",
            "partizioni": {ATTO + "/art-1": ["articolo", "1", None, None, "Testo", None, None, ATTO]},
            "vigenza_atto": None,
            "ref": [],
            "ins": {},
        }
        if nomi:
            rec["attachment_non_letti"] = nomi
        with gzip.open(L / "stor" / ("V%d.json.gz" % j), "wt", encoding="utf-8") as f:
            json.dump(rec, f)
        (L / "akn" / ("000U0001_%s.xml" % R)).write_bytes(akn)
    return {"L": str(L), "D": str(tmp_path), "id": ATTO, "codice": "000U0001", "ver": ver}


def _storico(tmp_path):
    v0 = _akn(("Tabella A", _p("TABELLA A", PAROLE)), ("Tabella B", _p("TABELLA B", PAROLE)))
    v1 = _akn(
        ("Tabella A", _p("TABELLA A", "((TABELLA ABROGATA DAL D.LGS. 3 MARZO 2012, N. 7))")),
        ("Tabella B", _p("TABELLA B", PAROLE + " nuova")),
    )
    v2 = _akn(
        ("Tabella A", _p("TABELLA A", "((TABELLA ABROGATA DAL D.LGS. 3 MARZO 2012, N. 7))")),
        ("Tabella C", _p("TABELLA C", "")),
    )
    ctx = _scrivi(
        tmp_path,
        [
            (None, "20091231", ["Tabella A", "Tabella B"], v0),
            ("20100101", "20191231", ["Tabella A", "Tabella B"], v1),
            ("20200101", "20261031", ["Tabella A", "Tabella C"], v2),
        ],
    )
    return S.storicizza_atto({}, ctx)


def test_lo_storico_da_testo_solo_dall_ultima_versione_in_cui_il_nodo_c_e(tmp_path):
    st = _storico(tmp_path)
    al = st["allegati_non_letti"]
    a, b, c = (al[ATTO + "/annesso-" + k] for k in ("tabella-a", "tabella-b", "tabella-c"))
    assert (a["con_testo"], a["testo"], a["motivo_senza_testo"], a["classe_testo"], a["versione_testo"]) == (
        False,
        None,
        "abrogato",
        "solo_segnaposto",
        2,
    )
    assert (
        b["con_testo"] is True
        and b["versione_testo"] == 1
        and b["testo"].endswith("nuova")
        and b["tipo_testo"] == "testo"
    )
    assert b["n_parole"] == len(PAROLE.split()) + 1 and b["motivo_senza_testo"] == ""
    assert (c["con_testo"], c["motivo_senza_testo"], c["classe_testo"]) == (False, "vuoto", "vuoto")


def test_l_esportazione_scrive_il_testo_e_il_motivo_nei_nodi_allegato(tmp_path):
    st = _storico(tmp_path / "w")
    out = tmp_path / "grafo" / "csv"
    GE.esporta(argparse.Namespace(storici=str(tmp_path / "w" / "storico"), out=str(out), src="", campione=""))
    righe = {r["id:ID"]: r for r in csv.DictReader(open(out / "nodi_allegato.csv", encoding="utf-8"))}
    assert set(righe) == {ATTO + "/annesso-tabella-a", ATTO + "/annesso-tabella-b", ATTO + "/annesso-tabella-c"}
    b = righe[ATTO + "/annesso-tabella-b"]
    assert (b["con_testo:boolean"], b["motivo_senza_testo"], b["classe_testo"], b["versione_testo:long"]) == (
        "true",
        "",
        "leggibile",
        "1",
    )
    assert b["testo"].endswith("nuova") and b["letto:boolean"] == "false"
    a = righe[ATTO + "/annesso-tabella-a"]
    assert (a["con_testo:boolean"], a["motivo_senza_testo"], a["testo"]) == ("false", "abrogato", "")
    man = json.load(open(out / "MANIFEST.json"))["conteggi"]
    assert man["Allegato"] == 3 and man["Allegato_con_testo"] == 1 and man["Allegato_senza_testo|abrogato"] == 1
    assert man["HA_ALLEGATO"] == 3
