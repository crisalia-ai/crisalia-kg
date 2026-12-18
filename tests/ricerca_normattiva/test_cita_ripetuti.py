"""Tests for `ricerca_normattiva.cita_ripetuti`, `ricerca_normattiva.storicizza`."""

from ricerca_normattiva import cita_ripetuti as CR
from ricerca_normattiva import storicizza as S

DUP = [
    {
        "id_canonico": "rd-1861-408",
        "id": "rd-1861-408~061U9202",
        "codice": "061U9202",
        "data_atto": "18611117",
        "data_atto_primo": "18611229",
    },
    {
        "id_canonico": "rd-1861-408",
        "id": "rd-1861-408~061U9206",
        "codice": "061U9206",
        "data_atto": "18611229",
        "data_atto_primo": "18611229",
    },
]
G = CR.gruppi_da_duplicati(DUP, {"rd-1861-408": "061U0408"})
C3 = G["rd-1861-408"]


def mai(_):
    raise AssertionError("risolutore chiamato senza bisogno")


def test_gruppi_e_iso():
    assert [x["id"] for x in C3] == ["rd-1861-408", "rd-1861-408~061U9202", "rd-1861-408~061U9206"]
    assert [x["data"] for x in C3] == ["1861-12-29", "1861-11-17", "1861-12-29"]
    assert C3[0]["codice"] == "061U0408"
    assert CR.iso("18610804") == "1861-08-04" and CR.iso("1861-08-04") == "1861-08-04" and CR.iso("") is None


def test_date_scritte():
    assert CR.date_scritte(["regio decreto 17 novembre 1861, n. 408"]) == {"1861-11-17"}
    assert CR.date_scritte(["R.D. 1° dicembre 1861 n. 408", "r.d. 29/12/1861, n. 408"]) == {"1861-12-01", "1861-12-29"}
    assert CR.date_scritte(["art. 3 del regio decreto n. 408 del 1861"]) == set()


def test_codice_scritto():
    c = {"forme": ["R.D. n. 408 del 1861 (061U9206)"], "dal": "1900-01-01"}
    assert CR.assegna("legge-1900-1", "19000101", c, C3, mai, "atto") == (
        "rd-1861-408~061U9206",
        "codice",
        [x["id"] for x in C3],
    )


def test_autocitazione_nello_storico_rinominato():
    c = {"forme": ["articolo 2"], "dal": "1862-02-12"}
    assert CR.assegna("rd-1861-408~061U9206", "18611229", c, C3, mai, "articolo")[:2] == (
        "rd-1861-408~061U9206",
        "autocitazione",
    )
    assert CR.assegna("rd-1861-408", "18611229", c, C3, mai, "articolo")[:2] == ("rd-1861-408", "autocitazione")


def test_data_scritta_unica():
    c = {"forme": ["regio decreto 17 novembre 1861, n. 408"], "dal": "1900-01-01"}
    assert CR.assegna("legge-1900-1", "19000101", c, C3, mai, "atto")[:2] == ("rd-1861-408~061U9202", "data_scritta")


def test_data_scritta_con_due_atti_dello_stesso_giorno_poi_partizione():
    c = {"forme": ["art. 7 del regio decreto 29 dicembre 1861, n. 408"], "dal": "1900-01-01"}

    def ris(x):
        return (x + "/art-7", "articolo", "risolta" if x == "rd-1861-408~061U9206" else "non_risolta", None)

    assert CR.assegna("legge-1900-1", "19000101", c, C3, ris, "articolo")[:2] == ("rd-1861-408~061U9206", "partizione")


def test_data_citante_esclude_un_atto_successivo():
    c = {"forme": ["regio decreto n. 408"], "dal": "1861-12-01"}
    assert CR.assegna("legge-1861-999", "18611201", c, C3, mai, "atto")[:2] == ("rd-1861-408~061U9202", "data_citante")
    c2 = {"forme": ["regio decreto n. 408"], "dal": None}
    assert CR.assegna("legge-1861-999", "18611201", c2, C3, mai, "atto")[:2] == ("rd-1861-408~061U9202", "data_citante")


def test_ambiguo_con_i_candidati_e_non_il_primo():
    c = {"forme": ["regio decreto n. 408 del 1861"], "dal": "1900-01-01"}
    assert CR.assegna("legge-1900-1", "19000101", c, C3, mai, "atto") == (None, "ambiguo", [x["id"] for x in C3])
    c2 = {"forme": ["art. 1 del regio decreto 29 dicembre 1861, n. 408"], "dal": "1900-01-01"}
    r = CR.assegna(
        "legge-1900-1", "19000101", c2, C3, lambda x: (x + "/art-1", "articolo", "risolta", None), "articolo"
    )
    assert r == (None, "ambiguo", ["rd-1861-408", "rd-1861-408~061U9206"])


def test_una_regola_che_non_lascia_nessuno_non_si_applica():
    c = {"forme": ["regio decreto 5 marzo 1861, n. 408"], "dal": "1861-12-01"}
    assert CR.assegna("legge-1861-999", "18611201", c, C3, mai, "atto")[:2] == ("rd-1861-408~061U9202", "data_citante")


def _storici():
    a = {"atto": "rd-1861-408", "partizioni": {"rd-1861-408/art-1": {}}, "citazioni": []}
    b = {
        "atto": "rd-1861-408~061U9202",
        "partizioni": {"rd-1861-408~061U9202/art-1": {}, "rd-1861-408~061U9202/art-2": {}},
        "citazioni": [],
    }
    c = {"atto": "rd-1861-408~061U9206", "partizioni": {"rd-1861-408~061U9206/art-1": {}}, "citazioni": []}
    x = {
        "atto": "legge-1900-1",
        "partizioni": {"legge-1900-1/art-1": {}},
        "citazioni": [
            {
                "partizione": "legge-1900-1/art-1",
                "atto_citato": "rd-1861-408",
                "frammento": "art_2",
                "forme": ["art. 2 del r.d. n. 408"],
                "dal": "1900-01-01",
                "al": None,
            },
            {
                "partizione": "legge-1900-1/art-1",
                "atto_citato": "rd-1861-408",
                "frammento": "art_1",
                "forme": ["art. 1 del r.d. n. 408"],
                "dal": "1900-01-01",
                "al": None,
            },
            {
                "partizione": "legge-1900-1/art-1",
                "atto_citato": "legge-1900-1",
                "frammento": "art_1",
                "forme": ["articolo 1"],
                "dal": "1900-01-01",
                "al": None,
            },
            {
                "partizione": "legge-1900-1/art-1",
                "atto_citato": None,
                "frammento": "x",
                "forme": [],
                "dal": None,
                "al": None,
            },
        ],
    }
    return [a, b, c, x]


def test_risolvi_con_ripetuti_separa_e_marca():
    occ, stati, ass = CR.risolvi_con_ripetuti(_storici(), G, {"legge-1900-1": "1900-01-01"})
    assert occ[0][1] == "rd-1861-408~061U9202/art-2" and occ[0][3] == "risolta" and occ[0][8] == "partizione"
    assert occ[1][3] == "ambiguo" and occ[1][8] == "ambiguo" and occ[1][9] == [x["id"] for x in C3]
    assert occ[2][1] == "legge-1900-1/art-1" and occ[2][8] == "unico" and occ[2][9] == []
    assert stati == {"risolta": 2, "ambiguo": 1, "href_non_riconosciuto": 1}
    assert ass == {"partizione": 1, "ambiguo": 1, "unico": 1}


def test_senza_ripetuti_uguale_a_storicizza_risolvi():
    st = _storici()
    occ0, stati0 = S.risolvi(st)
    occ, stati, ass = CR.risolvi_con_ripetuti(st, {}, {})
    assert [o[:8] for o in occ] == occ0 and stati == stati0 and set(ass) == {"unico"}
