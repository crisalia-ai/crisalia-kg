"""Tests for `parser.lettori`, `parser.struttura`."""

import xml.etree.ElementTree as ET

from parser.lettori import akn
from parser.struttura import Costruttore

A = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"


def _capoverso(testo):
    return ET.fromstring('<paragraph xmlns="%s"><content><p>%s</p></content></paragraph>' % (A, testo))


def _lettore():
    L = object.__new__(akn.LettoreAKN)
    L.b = Costruttore("x")
    L.b.apri_articolo("208", "Art. 208.")
    L.b.comma_("5", "5.", "Testo del comma 5.")
    return L


def test_lettere_in_capoversi_senza_numero():
    L = _lettore()
    for t in [
        "6. Nei casi di cui ai commi 4 e 5, il datore di lavoro comunica:",
        "a) le motivazioni;",
        "b) il livello di esposizione;",
        "c) il numero di lavoratori.",
    ]:
        L._paragrafo_numerato(_capoverso(t), "208")
    co6 = L.b.art["figli"][1]
    assert co6["num"] == "6" and [(f["tipo"], f["num"]) for f in co6["figli"]] == [
        ("lettera", "a"),
        ("lettera", "b"),
        ("lettera", "c"),
    ]


def test_lettera_fuori_serie_resta_paragrafo():
    L = _lettore()
    L._paragrafo_numerato(_capoverso("6. Il datore di lavoro, a condizione che:"), "208")
    L._paragrafo_numerato(_capoverso("b) siano adottate le misure."), "208")
    assert [f["tipo"] for f in L.b.art["figli"][1]["figli"]] == ["paragrafo"]


def test_dubbio_per_la_lettera_fuori_serie():
    L = _lettore()
    L._paragrafo_numerato(_capoverso("6. Il datore di lavoro, a condizione che:"), "208")
    L._paragrafo_numerato(_capoverso("b) siano adottate le misure."), "208")
    assert any("fuori serie" in d["cosa"] for d in L.b.interno["dubbi"])


def test_serie_che_continua_dopo_lettere_gia_aperte():
    L = _lettore()
    L._paragrafo_numerato(_capoverso("6. Il datore di lavoro comunica:"), "208")
    L.b.lettera_("a", "a)", "uno;")
    L.b.lettera_("b", "b)", "due;")
    L._paragrafo_numerato(_capoverso("c) tre."), "208")
    assert [f["num"] for f in L.b.art["figli"][1]["figli"]] == ["a", "b", "c"]
    assert any("lettera «c)» in un capoverso senza numero: aperta" in d["cosa"] for d in L.b.interno["dubbi"])
