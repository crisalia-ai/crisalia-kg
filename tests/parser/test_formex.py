"""Tests for `parser.lettori.formex`."""

import io
import zipfile

import pytest

from parser.lettori.formex import Formex

XML = """<?xml version="1.0" encoding="UTF-8"?>
<CONS.ACT><CONS.DOC>
<CONS.ANNEX><TITLE><TI><P>ALLEGATO I</P></TI><STI><P>Radiazioni di prova</P></STI></TITLE>
<CONTENTS>
<P>Esposizione in [J m<HT TYPE="SUP">- 2</HT>] e richiamo<HT TYPE="SUP">a</HT>; fattore N<HT TYPE="SUP">-<FT TYPE="DECIMAL">0,25</FT></HT>.</P>
<P><FORMULA><EXPR>E<HT TYPE="SUB">eff</HT><OP.CMP TYPE="EQ"/><SUM><UNDER>λ = 180</UNDER><OVER>400</OVER></SUM>E<HT TYPE="SUB">λ</HT><OP.MATH TYPE="MULT"/><FRACTION><DIVIDEND>dP</DIVIDEND><DIVISOR>d A</DIVISOR></FRACTION></EXPR></FORMULA></P>
<LIST><ITEM><NP><NO.P>3.</NO.P><TXT>Voce con tabella.</TXT><P><TBL COLS="2"><CORPUS>
<ROW><CELL COL="1" ROWSPAN="2">T</CELL><CELL COL="2">uno</CELL></ROW>
<ROW><CELL COL="2">due</CELL></ROW></CORPUS></TBL></P></NP></ITEM></LIST>
<TBL COLS="2"><CORPUS><ROW><CELL COL="1"><FORMULA>L<OP.CMP TYPE="EQ"/>10</FORMULA><P>per t</P></CELL><CELL COL="2">x</CELL></ROW><ROW><CELL COL="1">occhio</CELL><CELL COL="2"><P><TBL COLS="2"><CORPUS><ROW><CELL COL="1">a:</CELL><CELL COL="2">b</CELL></ROW></CORPUS></TBL></P></CELL></ROW></CORPUS>
<GR.NOTES><GR.ANNOTATION><ANNOTATION><P><DLIST><DLIST.ITEM><TERM>Nota 1:</TERM><DEFINITION>testo della nota</DEFINITION></DLIST.ITEM></DLIST></P></ANNOTATION></GR.ANNOTATION></GR.NOTES></TBL>
</CONTENTS></CONS.ANNEX>
</CONS.DOC></CONS.ACT>"""


@pytest.fixture
def formex(tmp_path):
    z = tmp_path / "prova.zip"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as f:
        f.writestr("prova.xml", XML)
    z.write_bytes(buf.getvalue())
    return Formex(z)


def test_elementi(formex, tmp_path):
    el = formex.elementi(1, {"ALLEGATO I": "Parte I"}, tmp_path / "figure", "x")
    testi = [e.get("testo") for e in el if e["tipo"] == "testo"]
    tabelle = [e["celle"] for e in el if e["tipo"] == "tabella"]
    assert testi[0] == "Parte I - Radiazioni di prova"
    assert testi[1] == "Esposizione in [J m⁻²] e richiamo(a); fattore N^{-0,25}."
    assert testi[2] == "Eeff = Σ da λ = 180 a 400 Eλ · dP/(d A)"
    assert testi[3] == "3. Voce con tabella."
    assert tabelle[0] == [["T", "uno"], ["", "due"]]
    assert tabelle[1] == [["L = 10 per t", "x"], ["occhio", "a: b"]]
    assert testi[4] == "Nota 1: testo della nota"
    assert all(e["pagina"] is None for e in el)
    assert [e["ordine"] for e in el] == list(range(1, len(el) + 1))


def test_titolo_senza_forma(formex, tmp_path):
    with pytest.raises(ValueError, match="ALLEGATO I"):
        formex.elementi(1, {}, tmp_path, "x")


def test_elemento_sconosciuto(tmp_path):
    z = tmp_path / "p.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("p.xml", XML.replace("<P>Esposizione", "<P><NUOVO>x</NUOVO>Esposizione"))
    with pytest.raises(ValueError, match="NUOVO"):
        Formex(z).elementi(1, {"ALLEGATO I": "Parte I"}, tmp_path, "x")
