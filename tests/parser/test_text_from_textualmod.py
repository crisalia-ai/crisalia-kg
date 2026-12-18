"""Tests for `parser.lettori`, `parser.struttura`."""

from parser.lettori import akn
from parser.struttura import Costruttore

XML = """<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0" xmlns:nakn="http://normattiva.it/akn/vocabulary">
<act><meta><analysis><passiveModifications>
<textualMod eId="pmod_1" type="insertion"><source href="#"/><destination href="#ins_9"/>
<new><nakn:text>((
 1. I valori sono fissati a:
 a) uno;
 b) due.
 2. Laddove a condizione che:
 a) tre;
 b) quattro. ))</nakn:text></new></textualMod>
<textualMod eId="pmod_2" type="insertion"><source href="#"/><destination href="#ins_1"/>
<new><nakn:text>((testo che c'è nel corpo))</nakn:text></new></textualMod>
</passiveModifications></analysis></meta>
<body><article eId="art_5"><num>Art. 5.</num><heading>Valori<ins eId="ins_1"/></heading>
<paragraph><content><p>1. I valori sono fissati a:</p></content></paragraph>
<paragraph><content><p>a) uno;</p></content></paragraph>
<paragraph><content><p>b) due.</p></content></paragraph>
<paragraph><content><p>2. Laddove a condizione che:</p></content></paragraph>
<paragraph><content/></paragraph>
<paragraph><content><p>b) quattro.</p></content></paragraph>
</article></body></act></akomaNtoso>"""


def test_testi_inseriti_senza_destinazione_nel_corpo():
    v = akn.Versione(XML.encode("utf-8"))
    ins = v.inseriti()
    assert [e for e, _ in ins] == ["pmod_1"]


def test_articolo_con_capoversi_vuoti_dai_metadati():
    L = object.__new__(akn.LettoreAKN)
    L.corrente = akn.Versione(XML.encode("utf-8"))
    par = L.corrente.articoli["5"].findall(akn.NS + "paragraph")
    eid, righe_tm = L._testo_dai_metadati(par, set())
    assert eid == "pmod_1"
    assert "a) tre;" in righe_tm and righe_tm[-1].startswith("b) quattro.")


def test_articolo_senza_capoversi_vuoti_non_si_tocca():
    L = object.__new__(akn.LettoreAKN)
    L.corrente = akn.Versione(XML.replace("<paragraph><content/></paragraph>", "").encode("utf-8"))
    par = L.corrente.articoli["5"].findall(akn.NS + "paragraph")
    assert L._testo_dai_metadati(par, set()) is None
