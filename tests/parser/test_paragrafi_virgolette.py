"""Tests for `parser.struttura`."""


def test_paragrafo_con_le_virgolette_continua_il_comma():
    from parser.struttura import Costruttore

    b = Costruttore("x")
    b.apri_articolo("1", "Articolo 1", None)
    b.comma_("1", "1.", "Sulla base del parere, le “procedure aziendali” relative ai")
    b.paragrafo("“lavori autorizzati” della Società risultanti nell’elenco sono aggiornate.")
    b.comma_("2", "2.", "Altro.")
    b.paragrafo("“Titolo tra virgolette” resta un paragrafo.")
    doc = b.documento(
        {"tipo": "dlgs", "numero": 1, "anno": 2000, "data": None, "titolo": "t"}, {}, {"tipo": "completo"}
    )
    co1, co2 = doc["partizioni"][0]["figli"]
    assert co1["testo"].endswith(
        "relative ai “lavori autorizzati” della Società risultanti nell’elenco sono aggiornate."
    )
    assert co1["figli"] == []
    assert [f["testo"] for f in co2["figli"]] == ["“Titolo tra virgolette” resta un paragrafo."]
