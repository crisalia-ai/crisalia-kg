"""Tests for `parser.lettori`, `parser.vigenza`, `parser.struttura`."""

import xml.etree.ElementTree as ET

from parser import lettori
from parser import vigenza as V
from parser.lettori import akn
from parser.struttura import Costruttore

A = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
SEG = "((PROVVEDIMENTO ABROGATO DAL D.P.R. 13 DICEMBRE 2010, N. 248))"
VIG = {"stato": "vigente", "data_testo": None, "abrogato_da": None}


def test_nome_dell_attachment_con_parentesi_davanti_al_segnaposto():
    x = V.segnaposto_solo_articolo_annesso(["Convenzione a)-art. 1 " + SEG], "Convenzione a)-art. 1", "1")
    assert x is not None and x["residuo"].startswith("((PROVVEDIMENTO ABROGATO")
    assert x["abrogato_da"] == "dpr-2010-248"


def test_intestazione_su_una_riga_sua_e_segnaposto_sulla_seguente():
    assert V.segnaposto_solo_articolo_annesso(["Regolamento-art. 1", SEG], "Regolamento-art. 1", "1") is not None


def test_il_nome_si_confronta_senza_spazi_e_senza_maiuscole_con_il_testo_della_fonte():
    nome = "Accordo economico per la vendita delle specialita' medicinali-art. 2"
    riga = "ACCORDO  economico per la vendita delle specialita'  medicinali-art. 2 " + SEG
    assert V.segnaposto_solo_articolo_annesso([riga], nome, "2") is not None


def test_senza_il_nome_vale_art_n_e_il_numero_deve_essere_quello_dell_articolo():
    assert V.segnaposto_solo_articolo_annesso(["Art. 2. " + SEG], "Altro-art. 2", "2") is not None
    assert V.segnaposto_solo_articolo_annesso(["Articolo 2 " + SEG], "Altro-art. 2", "2") is not None
    assert V.segnaposto_solo_articolo_annesso(["Art. 3. " + SEG], "Altro-art. 2", "2") is None


def test_testo_vero_segnaposto_con_altro_testo_e_solo_intestazione_non_sono_segnaposto():
    nome = "Regolamento-art. 4"
    assert V.segnaposto_solo_articolo_annesso([nome, "Gli argini dei fiumi sono divisi in tronchi."], nome, "4") is None
    assert V.segnaposto_solo_articolo_annesso([nome, SEG, "Visto, d'ordine di Sua Maesta'."], nome, "4") is None
    assert V.segnaposto_solo_articolo_annesso([nome], nome, "4") is None
    assert V.segnaposto_solo_articolo_annesso([], nome, "4") is None
    assert (
        V.segnaposto_solo_articolo_annesso([nome, "1. Testo.", "((2. COMMA ABROGATO DAL D.LGS. 1/2000))"], nome, "4")
        is None
    )


def test_piu_segnaposto_di_seguito_sono_solo_segnaposto():
    nome = "Regolamento-art. 5"
    x = V.segnaposto_solo_articolo_annesso(
        [nome, SEG + ".", "((ARTICOLO ABROGATO DAL R.D. 5 AGOSTO 1938, N. 1009))"], nome, "5"
    )
    assert x is not None


def test_l_apparato_e_i_richiami_di_nota_non_contano():
    nome = "Regolamento-art. 6"
    righe = [nome, SEG, "((3))", "----------------", "AGGIORNAMENTO (1)", "Testo dell'apparato che non e' l'articolo."]
    assert V.segnaposto_solo_articolo_annesso(righe, nome, "6") is not None
    assert V.segnaposto_solo_articolo_annesso([nome, SEG, "Testo che non e' apparato."], nome, "6") is None


def _lettore():
    class _V:
        data_espressione = "2026-10-03"

        def inseriti(self):
            return []

    L = object.__new__(akn.LettoreAKN)
    L.atto = {"id": "x", "profilo_ricerca": "attachment_articolo"}
    L.b = Costruttore("x")
    L.scelti = None
    L.sorgente, L.sorgente_scartata = [], []
    L.corrente = _V()
    L.vigenza_richiesta = None
    return L


def _radice(*attach):
    att = "".join(
        '<attachment><doc name="%s"><mainBody><paragraph><content><p>%s</p></content></paragraph></mainBody></doc>'
        "</attachment>" % (n, c)
        for n, c in attach
    )
    return ET.fromstring('<akomaNtoso xmlns="%s"><act><attachments>%s</attachments></act></akomaNtoso>' % (A, att))


def _articoli(L):
    return [f for a in L.b.allegati for f in a["figli"] if f["tipo"] == "articolo"]


def test_il_lettore_registra_gli_articoli_fatti_solo_di_segnaposto():
    L = _lettore()
    L._allegati(
        _radice(
            (
                "Convenzione a)-art. 1",
                "Convenzione a)-art. 1 <ins eId='i1'>((PROVVEDIMENTO ABROGATO DAL "
                "<ref href='#a'>D.P.R. 13 DICEMBRE 2010, N. 248</ref>))</ins>",
            ),
            ("Convenzione a)-art. 2", "Convenzione a)-art. 2. Il testo vero dell'articolo."),
            (
                "Convenzione a)-art. 3",
                "Convenzione a)-art. 3. <ins eId='i3'>((ARTICOLO ABROGATO DAL R.D. 5 AGOSTO "
                "1938, N. 1009))</ins> Visto, d'ordine.",
            ),
        )
    )
    a1, a2, a3 = _articoli(L)
    ss = L._annessi_ss
    assert id(a1) in ss and ss[id(a1)]["abrogato_da"] == "dpr-2010-248"
    assert id(a2) not in ss and id(a3) not in ss


def test_gli_articoli_registrati_vanno_nell_interno_del_documento_con_il_loro_id():
    L = _lettore()
    L._allegati(
        _radice(
            ("Regolamento-art. 1", "Regolamento-art. 1 ((ARTICOLO ABROGATO DAL R.D. 5 AGOSTO 1938, N. 1009))"),
            ("Regolamento-art. 2", "Regolamento-art. 2. Testo vero."),
        )
    )
    cont = L.b.allegati[0]
    cont["id"] = "x/all-1"
    for f in cont["figli"]:
        f["id"] = "x/all-1/art-" + f["num"]
        for k, p in enumerate(f["figli"], 1):
            p["id"] = "%s/par-%d" % (f["id"], k)
    doc = {"id": "x", "partizioni": [], "allegati": [cont], "_interno": {}}
    L._dichiara_annessi_solo_segnaposto(doc)
    assert list(doc["_interno"]["annessi_solo_segnaposto"]) == ["x/all-1/art-1"]
    assert doc["_interno"]["annessi_solo_segnaposto"]["x/all-1/art-1"]["abrogato_da"] == "rd-1938-1009"
    L2 = _lettore()
    d2 = {"id": "x", "partizioni": [], "allegati": [], "_interno": {}}
    L2._dichiara_annessi_solo_segnaposto(d2)
    assert "annessi_solo_segnaposto" not in d2["_interno"]


ATTO = "dluog-1917-1669"
CONT = ATTO + "/all-2"


def _art(num, vig=None, figli=2):
    aid = "%s/art-%s" % (CONT, num)
    return {
        "id": aid,
        "tipo": "articolo",
        "num": num,
        "vigenza": vig or dict(VIG),
        "figli": [
            {"id": "%s/par-%d" % (aid, k), "tipo": "paragrafo", "num": str(k), "testo": "Testo %d" % k, "figli": []}
            for k in range(1, figli + 1)
        ],
    }


def _doc(articoli, sorgente, a3=(), profilo="attachment_articolo"):
    cont = {"id": CONT, "tipo": "allegato", "num": "2", "figli": articoli, "vigenza": dict(VIG)}
    interno = {"dubbi": [], "annessi_solo_segnaposto": sorgente, "provenienza": {}}
    if a3:
        interno["vigenza_dal_contenitore"] = [{"id": i, "prima": dict(VIG), "contenitore": ATTO} for i in a3]
    if profilo:
        interno["profilo_ricerca"] = profilo
    return {"id": ATTO, "partizioni": [], "allegati": [cont], "_interno": interno}


def _x(ab="rd-1938-1009"):
    return {"abrogato_da": ab, "residuo": SEG}


def test_articolo_vigente_con_il_testo_del_giorno_prima_rimesso_da_d1_diventa_abrogato():
    a = _art("2")
    d = _doc([a], {a["id"]: _x()})
    V.articoli_annesso_solo_segnaposto(d)
    assert a["vigenza"] == {
        "stato": "abrogato",
        "data_testo": None,
        "abrogato_da": "rd-1938-1009",
        "data_abrogazione": None,
    }
    t = d["_interno"]["articoli_annesso_abrogati"][a["id"]]
    assert t["origine"] == "segnaposto_nella_fonte" and t["vigenza_prima"] == VIG and t["data_abrogazione"] is None
    assert [f["id"] for f in a["figli"]] == [a["id"] + "/par-1", a["id"] + "/par-2"]


def test_articolo_abrogato_dal_contenitore_o_dall_atto_prende_l_abrogante_e_la_data_del_segnaposto():
    atto = {
        "stato": "abrogato",
        "data_testo": "1917-11-16",
        "abrogato_da": "legge-2025-56",
        "data_abrogazione": "2025-05-09",
    }
    a = _art("10", vig=dict(atto))
    d = _doc([a], {a["id"]: _x("rd-1938-1009")}, a3=[a["id"]])
    V.articoli_annesso_solo_segnaposto(d)
    assert a["vigenza"] == {
        "stato": "abrogato",
        "data_testo": "1917-11-16",
        "abrogato_da": "rd-1938-1009",
        "data_abrogazione": None,
    }
    assert d["_interno"]["articoli_annesso_abrogati"][a["id"]]["vigenza_prima"] == atto
    b = _art("11", vig=dict(atto))
    d2 = _doc([b], {b["id"]: _x(None)}, a3=[b["id"]])
    V.articoli_annesso_solo_segnaposto(d2)
    assert b["vigenza"]["abrogato_da"] == "legge-2025-56" and b["vigenza"]["data_abrogazione"] is None


def test_articolo_gia_abrogato_da_d1_per_conto_suo_non_cambia_ed_entra_nella_traccia():
    ab = {
        "stato": "abrogato",
        "data_testo": "1926-07-23",
        "abrogato_da": "rd-1938-1009",
        "data_abrogazione": "1938-08-05",
    }
    a = _art("1", vig=dict(ab))
    d = _doc([a], {a["id"]: _x("dlgs-2010-212")})
    V.articoli_annesso_solo_segnaposto(d)
    assert a["vigenza"] == ab
    assert d["_interno"]["articoli_annesso_abrogati"][a["id"]] == {
        "abrogato_da": "rd-1938-1009",
        "data_abrogazione": "1938-08-05",
        "origine": "segnaposto_nell_articolo",
    }


def test_gli_articoli_gia_nella_traccia_della_regola_dei_paragrafi_non_si_toccano():
    a = _art("3")
    d = _doc([a], {a["id"]: _x()})
    gia = {
        a["id"]: {
            "abrogato_da": "x-1-1",
            "data_abrogazione": "1940-01-01",
            "origine": "paragrafi_abrogati",
            "vigenza_prima": dict(VIG),
        }
    }
    d["_interno"]["articoli_annesso_abrogati"] = dict(gia)
    V.articoli_annesso_solo_segnaposto(d)
    assert d["_interno"]["articoli_annesso_abrogati"] == gia and a["vigenza"] == VIG


def test_senza_registrazione_o_con_un_nodo_che_non_e_un_articolo_non_cambia_nulla():
    a = _art("4")
    V.articoli_annesso_solo_segnaposto(_doc([a], {}))
    assert a["vigenza"] == VIG
    p = a["figli"][0]
    d = _doc([a], {p["id"]: _x(), "x/inesistente": _x()})
    V.articoli_annesso_solo_segnaposto(d)
    assert a["vigenza"] == VIG and "articoli_annesso_abrogati" not in d["_interno"]


def test_leggi_atto_chiama_la_regola_dopo_a3(monkeypatch):
    atto = {
        "stato": "abrogato",
        "data_testo": "1917-11-16",
        "abrogato_da": "legge-2025-56",
        "data_abrogazione": "2025-05-09",
    }
    a = _art("10")
    d = _doc([a], {a["id"]: _x()})
    d["vigenza"] = dict(atto)
    d["tipo_documento"] = "atto"
    d["allegati"][0].pop("vigenza")
    monkeypatch.setattr(lettori, "_leggi", lambda caso: d)
    out = lettori.leggi_atto({"id": ATTO})
    n = out["allegati"][0]["figli"][0]
    assert n["vigenza"]["stato"] == "abrogato" and n["vigenza"]["abrogato_da"] == "rd-1938-1009"
    assert n["vigenza"]["data_abrogazione"] is None
    assert out["_interno"]["articoli_annesso_abrogati"][a["id"]]["vigenza_prima"] == atto
    assert out["vigenza"] == atto


def test_le_pubblicazioni_non_passano_dalla_regola(monkeypatch):
    a = _art("10")
    d = _doc([a], {a["id"]: _x()})
    d["tipo_documento"] = "pubblicazione"
    monkeypatch.setattr(lettori, "_leggi", lambda caso: d)
    lettori.leggi_atto({"id": ATTO})
    assert a["vigenza"] == VIG


def test_la_costruzione_del_documento_dichiara_gli_annessi_solo_segnaposto():
    import inspect

    src = inspect.getsource(akn.LettoreAKN._leggi)
    assert "self._dichiara_annessi_solo_segnaposto(doc)" in src
    assert src.index("self._dichiara_annessi_solo_segnaposto(doc)") < src.index("vigenza.applica(doc")
