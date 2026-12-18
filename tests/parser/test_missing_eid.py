"""Tests for `parser.struttura`."""

from parser.struttura import Costruttore, nel_file


def _doc(b):
    return b.documento(
        {"tipo": "legge", "numero": 1, "anno": 2000, "data": "2000-01-01", "titolo": "Prova"},
        {"scelta": "akn"},
        {"tipo": "completo"},
    )


def test_provenienza_senza_eid_prende_quella_dell_articolo():
    b = Costruttore("x")
    b.apri_articolo("4", "Art. 4.", prov={"eId": "art_4"})
    b.comma_("1", "1.", "Primo comma.", prov={"eId": "art_4__para_1"})
    b.comma_("1-bis", "1-bis.", "Comma inserito, capoverso senza eId.", prov={"eId": None})
    doc = _doc(b)
    prov = doc["_interno"]["provenienza"]
    assert prov["x/art-4/co-1"] == {"eId": "art_4__para_1"}
    assert prov["x/art-4/co-1-bis"] == {"eId": "art_4"}
    assert nel_file(prov["x/art-4/co-1-bis"]) == {"eId": "art_4"}


def test_provenienza_senza_eid_di_un_figlio_prende_quella_del_padre_con_eid():
    b = Costruttore("x")
    b.apri_articolo("4", "Art. 4.", prov={"eId": "art_4"})
    b.comma_("2", "2.", "Elenco:", prov={"eId": "art_4__para_2"})
    b.lettera_("a", "a)", "prima;", prov={"eId": None})
    doc = _doc(b)
    prov = doc["_interno"]["provenienza"]
    assert prov["x/art-4/co-2/lett-a"] == {"eId": "art_4__para_2"}


def test_provenienza_con_eid_non_cambia():
    b = Costruttore("x")
    b.apri_articolo("4", "Art. 4.", prov={"eId": "art_4"})
    b.comma_("1", "1.", "Primo.", prov={"eId": "art_4__para_1"})
    b.comma_("2", "2.", "Secondo.", prov={"elemento": "preamble"})
    doc = _doc(b)
    prov = doc["_interno"]["provenienza"]
    assert prov["x/art-4/co-1"] == {"eId": "art_4__para_1"}
    assert prov["x/art-4/co-2"] == {"elemento": "preamble"}
