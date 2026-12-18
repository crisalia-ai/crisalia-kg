"""Tests for `parser.rendi`."""

from parser.rendi import in_markdown


def test_paragrafo_con_etichetta_generata():
    doc = {
        "id": "x",
        "estremi": {"tipo": "dpr", "numero": 1, "anno": 1955, "data": "1955-04-27", "titolo": "T"},
        "allegati": [],
        "partizioni": [
            {
                "id": "x/par-1",
                "tipo": "paragrafo",
                "num": "1",
                "figli": [],
                "testo": "la formazione generale;",
                "etichetta_generata": "•",
            },
            {"id": "x/par-2", "tipo": "paragrafo", "num": "2", "figli": [], "testo": "senza etichetta"},
        ],
    }
    md = in_markdown(doc)
    assert "• la formazione generale;" in md
    assert "\nsenza etichetta\n" in md


from parser.rendi import riga_di_stato, righe_di_stato


def _ab(data, da="dlgs-2008-81"):
    return {"stato": "abrogato", "data_testo": None, "abrogato_da": da, "data_abrogazione": data}


def _art(num, vig=None, figli=()):
    a = {
        "id": "x/art-%s" % num,
        "tipo": "articolo",
        "num": num,
        "etichetta": "Art. %s." % num,
        "rubrica": "Rubrica %s" % num,
        "figli": list(figli),
    }
    if vig:
        a["vigenza"] = vig
    return a


def _co(pid, num, testo, vig=None):
    c = {"id": pid, "tipo": "comma", "num": num, "etichetta": "%s." % num, "testo": testo, "figli": []}
    if vig:
        c["vigenza"] = vig
    return c


def test_atto_vigente_partizioni_abrogate():
    doc = {
        "id": "x",
        "estremi": {"tipo": "dpr", "numero": 1, "anno": 1955, "data": "1955-04-27", "titolo": "T"},
        "allegati": [],
        "partizioni": [
            _art(
                "1",
                figli=[
                    _co("x/art-1/co-1", "1", "testo vigente"),
                    _co("x/art-1/co-2", "2", "testo di prima", _ab("2010-01-01")),
                ],
            ),
            _art("2", _ab("2009-08-20"), figli=[_co("x/art-2/co-1", "1", "testo abrogato")]),
        ],
    }
    md = in_markdown(doc)
    assert "#### Art. 1. Rubrica 1\n\n1. testo vigente\n\n2. (abrogato)\n" in md
    assert "#### Art. 2. (abrogato)\n" in md
    assert "testo di prima" not in md and "testo abrogato" not in md and "Rubrica 2" not in md
    assert righe_di_stato(doc) == {"2. (abrogato)", "#### Art. 2. (abrogato)"}


def test_atto_abrogato_per_intero_testo_alla_data():
    doc = {
        "id": "x",
        "estremi": {"tipo": "dpr", "numero": 1, "anno": 1955, "data": "1955-04-27", "titolo": "T"},
        "allegati": [],
        "vigenza": dict(_ab("2008-05-15"), articolo_abrogante="304"),
        "partizioni": [
            _art(
                "1",
                _ab("2008-05-15"),
                figli=[
                    _co("x/art-1/co-1", "1", "testo alla data"),
                    _co("x/art-1/co-2", "2", "gia' tolto", _ab("2003-01-01", "dl-2002-1")),
                ],
            ),
            _art("2", _ab("2002-01-23", "dpr-2001-462"), figli=[_co("x/art-2/co-1", "1", "abrogato prima")]),
        ],
    }
    md = in_markdown(doc)
    assert md.startswith(
        "# D.P.R. 27 aprile 1955, n. 1\n\nT\n\nAbrogato dal 15/05/2008 (D.Lgs. 81/2008, art. 304)\n\n#### Art. "
        "1. Rubrica 1\n\n1. testo alla data\n\n2. (abrogato)\n"
    )
    assert "#### Art. 2. (abrogato)" in md and "abrogato prima" not in md


def test_riga_di_stato():
    assert (
        riga_di_stato(dict(_ab("2008-05-15"), articolo_abrogante="304"))
        == "Abrogato dal 15/05/2008 (D.Lgs. 81/2008, art. 304)"
    )
    assert (
        riga_di_stato(
            {
                "stato": "abrogato",
                "data_testo": None,
                "abrogato_da": "di-2019-01-22",
                "data_abrogazione": None,
                "articolo_abrogante": "6",
            }
        )
        == "Abrogato (D.I. 22/01/2019, art. 6)"
    )
    assert riga_di_stato(_ab("2008-05-15", None)) == "Abrogato dal 15/05/2008"


def test_abrogata_senza_etichetta_e_sigla_sconosciuta():
    import pytest

    from parser.rendi import sigla

    co = {"id": "x/art-1/co-3", "tipo": "comma", "num": "3", "testo": "t", "figli": [], "vigenza": _ab("2010-01-01")}
    doc = {
        "id": "x",
        "estremi": {"tipo": "dpr", "numero": 1, "anno": 1955, "data": "1955-04-27", "titolo": "T"},
        "allegati": [],
        "partizioni": [_art("1", figli=[co])],
    }
    assert "\n3. (abrogato)\n" in in_markdown(doc)
    assert sigla("dlgs-2008-81") == "D.Lgs. 81/2008" and sigla("di-2019-01-22") == "D.I. 22/01/2019"
    for x in ("reg_ue-2008-1272", "xyz-2008-1"):
        with pytest.raises(ValueError):
            sigla(x)


def test_intestazione_con_gli_estremi():
    import pytest

    from parser.rendi import estremi_atto

    assert estremi_atto({"tipo": "dpr", "numero": 547, "data": "1955-04-27"}) == "D.P.R. 27 aprile 1955, n. 547"
    assert estremi_atto({"tipo": "di", "numero": None, "data": "2013-03-04"}) == "D.I. 4 marzo 2013"
    assert estremi_atto({"tipo": "dlgs", "numero": 81, "data": "2008-04-09"}) == "D.Lgs. 9 aprile 2008, n. 81"
    assert estremi_atto({"tipo": "dm", "numero": None, "data": "2012-07-01"}) == "D.M. 1° luglio 2012"
    with pytest.raises(ValueError):
        estremi_atto({"tipo": "xyz", "data": None})
    doc = {
        "id": "x",
        "estremi": {"tipo": "legge", "numero": 123, "anno": 2007, "data": "2007-08-03", "titolo": "Misure."},
        "allegati": [],
        "partizioni": [],
    }
    assert in_markdown(doc) == "# L. 3 agosto 2007, n. 123\n\nMisure.\n"
