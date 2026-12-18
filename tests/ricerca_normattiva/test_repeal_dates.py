"""Tests for `parser.vigenza`, `ricerca_normattiva.repeal_dates`, `parser.completezza_grezza`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from parser import vigenza as V
from ricerca_normattiva import repeal_dates as D

SEG = "((ARTICOLO ABROGATO DALLA L. 19 MAGGIO 1975, N. 151))"


def art(i, testo=None, rubrica=None, figli=None):
    return {
        "id": "x/art-%s" % i,
        "tipo": "articolo",
        "num": str(i),
        "etichetta": "Art. %s" % i,
        "rubrica": rubrica,
        "testo": testo,
        "figli": figli or [],
    }


def doc(*arts):
    return {
        "id": "x",
        "partizioni": list(arts),
        "allegati": [],
        "_interno": {},
        "sorgente": {"data_espressione": "2000-01-01"},
    }


def test_stato_compatto_come_vigenza_stato():
    d = doc(
        art(1, SEG),
        art(2, "Testo vivo."),
        art(3),
        art(4, "Testo ((...)) con soppressione."),
        {
            "id": "x/tit-1",
            "tipo": "titolo",
            "num": "1",
            "etichetta": "Titolo I",
            "rubrica": "Delle cose. TITOLO ABROGATO DALLA L. 1, N. 1",
            "testo": None,
            "figli": [],
        },
    )
    idx = D.compatta(d)
    voci = [
        {"id": "x/art-1", "tipo": "partizione"},
        {"id": "x/art-2", "tipo": "partizione"},
        {"id": "x/art-3", "tipo": "partizione"},
        {"id": "x/art-9", "tipo": "partizione"},
        {"id": "x/tit-1", "tipo": "contenitore"},
        {"id": "x/art-4", "tipo": "frammento", "campo": "testo", "frammento": "((...))"},
        {"id": "x/art-2", "tipo": "frammento", "campo": "testo", "frammento": "((...))"},
    ]
    ind = V._indice(d)
    for v in voci:
        assert D.stato_versione(idx, v) == V.stato(ind.get(v["id"]), v), v
    assert [D.chiave(v) for v in idx["voci"]] == [V.chiave(v) for v in V.trova(d["partizioni"])]


def versioni(n):
    return [
        {
            "V": j,
            "R": "200001%02d" % (2 * j + 1),
            "inizio": None if j == 0 else "200001%02d" % (2 * j),
            "espressione": "x%d" % j,
        }
        for j in range(n)
    ]


def indice_da(stati, tipo="partizione", fr=None):
    def idx(j):
        s = stati[j]
        if tipo == "partizione":
            nodi = (
                {}
                if s == "assente"
                else {
                    "x/art-1": (
                        "articolo",
                        s == "segnaposto",
                        True,
                        None,
                        SEG if s == "segnaposto" else "t",
                        (),
                        (),
                        False,
                    )
                }
            )
        else:
            nodi = (
                {}
                if s == "assente"
                else {
                    "x/art-1": ("articolo", False, True, None, ("a " + fr) if s == "segnaposto" else "a", (), (), False)
                }
            )
        return {"nodi": nodi, "voci": [], "cnr": []}

    return idx


VOCE = {"id": "x/art-1", "tipo": "partizione"}


def test_data_e_versione_del_giorno_prima():
    st = ["testo", "testo", "testo", "segnaposto", "segnaposto", "segnaposto"]
    v = D.risali_voce(VOCE, 5, versioni(6), indice_da(st), V.abrogato_da, D.testo_voce)
    assert v["esito"] == "ok" and v["versione_d"] == 3 and v["versione_prec"] == 2
    assert v["data"] == "20000106" and v["vigenza_prec"] == "20000105"
    assert v["abrogato_da"] == V.abrogato_da(SEG) and v["abrogato_da"]
    assert v["espressione_prec"] == "x2" and v["espressione_d"] == "x3"


def test_serie_interrotta_vale_l_ultima():
    st = ["testo", "segnaposto", "testo", "segnaposto", "segnaposto"]
    v = D.risali_voce(VOCE, 4, versioni(5), indice_da(st), V.abrogato_da, D.testo_voce)
    assert v["esito"] == "ok" and v["versione_d"] == 3 and v["versione_prec"] == 2


def test_partizione_sparita_prima_del_segnaposto():
    st = ["testo", "testo", "assente", "assente", "segnaposto"]
    v = D.risali_voce(VOCE, 4, versioni(5), indice_da(st), V.abrogato_da, D.testo_voce)
    assert v["esito"] == "ok" and v["versione_prec"] == 1 and v["versione_d"] == 2
    assert v["data"] == D.giorno_dopo(versioni(5)[1]["R"]) and "segnaposto dal" in v["nota"]


def test_senza_testo_prima_non_si_ricostruisce():
    st = ["assente", "assente", "segnaposto"]
    v = D.risali_voce(VOCE, 2, versioni(3), indice_da(st), V.abrogato_da, D.testo_voce)
    assert v["esito"].startswith("verifica fallita")


def test_segnaposto_gia_nell_originale_e_non_contiguo():
    v = D.risali_voce(VOCE, 2, versioni(3), indice_da(["segnaposto"] * 3), V.abrogato_da, D.testo_voce)
    assert v["esito"].startswith("verifica fallita")
    ver = versioni(3)
    ver[2]["inizio"] = "20000115"
    v = D.risali_voce(VOCE, 2, ver, indice_da(["testo", "testo", "segnaposto"]), V.abrogato_da, D.testo_voce)
    assert v["esito"].startswith("versioni non contigue")


def test_non_segnaposto_alla_versione_di_partenza():
    v = D.risali_voce(VOCE, 1, versioni(2), indice_da(["testo", "testo"]), V.abrogato_da, D.testo_voce)
    assert v["esito"].startswith("segnaposto assente alla data di partenza")


def test_frammento_senza_partizione_prima():
    fr = "((...))"
    voce = {"id": "x/art-1", "tipo": "frammento", "campo": "testo", "frammento": fr}
    v = D.risali_voce(
        voce,
        3,
        versioni(4),
        indice_da(["assente", "assente", "segnaposto", "segnaposto"], "frammento", fr),
        V.abrogato_da,
        D.testo_voce,
    )
    assert v["esito"] == "ok" and v["versione_d"] == 2 and "partizione non c'e'" in v["nota"]


def test_voci_annidate_del_giorno_prima():
    figlia = {"id": "x/art-1/co-1", "tipo": "partizione"}
    stati = {"x/art-1": ["testo", "testo", "segnaposto"], "x/art-1/co-1": ["testo", "segnaposto", "testo"]}

    def idx(j):
        nodi = {}
        for nid, s in stati.items():
            nodi[nid] = (
                "articolo" if "co" not in nid else "comma",
                s[j] == "segnaposto",
                True,
                None,
                SEG if s[j] == "segnaposto" else "t",
                (),
                (),
                False,
            )
        voci = [{"id": "x/art-1", "tipo": "partizione"}] if j == 2 else ([figlia] if j == 1 else [])
        return {"nodi": nodi, "voci": voci, "cnr": []}

    r = D.risali_versione(2, versioni(3), idx, V.abrogato_da)
    assert r["voci"]["x/art-1"]["esito"] == "ok" and r["voci"]["x/art-1"]["versione_prec"] == 1
    assert r["voci"]["x/art-1/co-1"]["esito"] == "ok" and r["voci"]["x/art-1/co-1"]["versione_prec"] == 0
    assert r["voci"]["x/art-1/co-1"]["fino_a"] == versioni(3)[1]["R"]


def test_provenienza_dell_antenato_per_i_paragrafi():
    P = "attachment_articolo"
    prov = {"x/all-1/art-5": {"nome": "CODICE CIVILE-art. 5"}}
    assert V._nodo_con_provenienza(prov, "x/all-1/art-5/par-4", P) == "x/all-1/art-5"
    assert V._nodo_con_provenienza(prov, "x/all-1/art-5", P) == "x/all-1/art-5"
    prov["x/all-1/art-5/par-4"] = {"eId": "p4"}
    assert V._nodo_con_provenienza(prov, "x/all-1/art-5/par-4", P) == "x/all-1/art-5/par-4"
    assert V._nodo_con_provenienza({}, "x/all-1/art-9/par-1", P) == "x/all-1/art-9/par-1"


def test_provenienza_dell_antenato_solo_con_il_profilo():
    prov = {"x/all-1/art-5": {"nome": "CODICE CIVILE-art. 5"}}
    assert V._nodo_con_provenienza(prov, "x/all-1/art-5/par-4") == "x/all-1/art-5/par-4"
    assert V._nodo_con_provenienza(prov, "x/all-1/art-5/par-4", "altro") == "x/all-1/art-5/par-4"


def test_tratto_da_paragrafo_e_una_riga():
    from parser import completezza_grezza as cg

    class G:
        n = 9
        righe_inizio = [0, 3, 6]

        def testo(self):
            return "abcdefghi"

    P = "attachment_articolo"
    s, e, nota = cg.tratto_da(G(), "def", "x/all-2/art-155/par-4", profilo=P)
    assert (s, e) == (3, 6) and "paragrafo" in nota
    assert cg.tratto_da(G(), "ghi", "x/all-2/art-155/par-9", profilo=P)[:2] == (6, 9)
    an = []
    s, e, nota = cg.tratto_da(G(), "def", "x/all-2/art-155/par-4", an)
    assert (s, e) == (3, 9) and "paragrafo" not in (nota or "") and an and "non riconosciuto" in an[0]["tipo"]


def test_etichetta_in_par1_solo_con_il_profilo():
    from parser import completezza_grezza as cg

    P = "attachment_articolo"
    et = ("Art. 2450-bis.", "x/all-2/art-2450-bis/par-1#testo", "testo")
    assert cg._nodo_dell_etichetta(et, P) == "x/all-2/art-2450-bis"
    assert cg._nodo_dell_etichetta(("Art. 2409 septiesdecies.1", "x/art-e/par-1#testo", "testo"), P) == "x/art-e"
    assert cg._nodo_dell_etichetta(et) is None
    assert cg._nodo_dell_etichetta(et, "altro") is None
    assert (
        cg._nodo_dell_etichetta(
            (
                "Art. 5 del presente decreto, il giudice provvede con ordinanza motivata e il resto",
                "x/art-5/par-1#testo",
                "testo",
            ),
            P,
        )
        is None
    )
    assert cg._nodo_dell_etichetta(("Art. 5.", "x/art-5/par-2#testo", "testo"), P) is None
    assert cg._nodo_dell_etichetta(("Art. 5", "x/art-5#etichetta", "etichetta")) == "x/art-5"
    assert cg._nodo_dell_etichetta(("Art. 5", "x/art-5#etichetta", "etichetta"), P) == "x/art-5"
