"""Tests for `parser.lettori`, `parser.normattiva`, `parser.config`."""

from parser.lettori import allegati_controllo as ac

TESTA = [
    ["EINECS (1)", "CAS (2)", "NOME DELLA SOSTANZA CHIMICA", "VALORE LIMITE", "", "Notazione (3)"],
    ["", "", "", "8 ore (4)", "", ""],
    ["", "", "", "mg/m³ (6)", "ppm (7)", ""],
]


def test_cifre_di_controllo():
    assert ac.cifra_cas("7726-95-6") and ac.cifra_cas("50-00-0") and ac.cifra_cas("1330-20-7")
    assert not ac.cifra_cas("7726-95-5") and not ac.cifra_cas("77269-56")
    assert ac.cifra_ce("231-778-1") and ac.cifra_ce("200-001-8")
    assert not ac.cifra_ce("231-778-2") and not ac.cifra_ce("231778-1")


def test_colonne_dall_intestazione():
    col = ac.colonne(TESTA)
    assert col["cas"] == 1 and col["ce"] == 0 and col["unita"] == {3: "mg/m³", 4: "ppm"}


def test_riga_valida_e_righe_che_falliscono():
    col = ac.colonne(TESTA)
    assert ac.controlla_riga(["231-778-1", "7726-95-6", "Bromo", "0,7", "0,1", "-"], col) == []
    assert ac.controlla_riga(["", "", "Polveri", "0,2(12) 0,05 (13)", "—", ""], col) == []
    motivi = [f["motivo"] for f in ac.controlla_riga(["231-778-2", "7726-95-5", "X", "0,7 ppm", "0,1", ""], col)]
    assert len(motivi) == 3 and "CAS" in motivi[0] and "CE" in motivi[1] and "mg/m³" in motivi[2]


def test_pagina_cas_contro_testo():
    t = {
        "pagina": 1,
        "numero": 1,
        "celle": TESTA
        + [
            ["231-778-1", "7726-95-6", "Bromo", "0,7", "0,1", "-"],
            ["200-001-8", "50-00-0", "Formaldeide", "0,37", "0,3", "-"],
        ],
    }
    testo = ["231-778-1 7726-95-6 Bromo 0,7 0,1 -", "riga senza numeri"]
    fallite, mancanti = ac.controlla_pagina([t], testo)
    assert [(f["riga"], f["valore"]) for f in fallite] == [(4, "50-00-0")]
    assert mancanti == []
    _, mancanti = ac.controlla_pagina([t], testo + ["200-001-8 50-00-0 Formaldeide", "x 64-17-5 y"])
    assert [m["valore"] for m in mancanti] == ["64-17-5"]


def test_colonne_mancanti_e_colonne_fuse():
    import pytest

    from parser.normattiva import DatoMancante

    with pytest.raises(DatoMancante):
        ac.colonne([["A", "B"], ["", ""], ["", ""]])
    col = ac.colonne(TESTA)
    motivi = [f["motivo"] for f in ac.controlla_riga(["231-778-1", "7726-95-6", "Bromo", "1,58 1", "0,1", "-"], col)]
    assert len(motivi) == 1 and "mg/m³" in motivi[0]


def _con_correzioni(monkeypatch, correzioni):
    from parser.config import carica as carica_vera

    cfg = dict(carica_vera())
    ag = dict(cfg["allegati_grafici"])
    ag["controllo_indipendente"] = dict(ag["controllo_indipendente"], correzioni=correzioni)
    cfg["allegati_grafici"] = ag
    monkeypatch.setattr(ac, "carica", lambda: cfg)


def test_correzione_decisa_e_righe_in_attesa(monkeypatch):
    _con_correzioni(monkeypatch, [{"pagina": 459, "valore": "231-945-8", "corretto": "231-954-8", "decisione": "D7"}])
    monkeypatch.setattr(ac, "righe_pagina", lambda pdf, n: ["231-954-8 7782-41-4 Fluoro", "231-778-1 7726-95-6 Bromo"])
    tab = {
        "tipo": "tabella",
        "pagina": 459,
        "numero": 1,
        "celle": TESTA
        + [
            ["231-945-8", "7782-41-4", "Fluoro", "1,58", "1", "-"],
            ["231-778-2", "7726-95-6", "Bromo", "0,7", "0,1", "-"],
        ],
    }
    esito = ac.applica({"elementi": [tab]}, pdf=None)
    assert tab["celle"][3][0] == "231-954-8" and len(tab["celle"]) == 5
    c = esito["correzioni"][0]
    assert (c["valore_pdf"], c["corretto"], c["riga"]) == ("231-945-8", "231-954-8", 4)
    assert "non valida" in c["prova"][0] and c["prova"][1].endswith("valida") and "non" not in c["prova"][1]
    assert [(r["riga"], r["valore"]) for r in esito["righe_in_attesa"]] == [(5, "231-778-2")]


def test_correzione_senza_cella(monkeypatch):
    import pytest

    _con_correzioni(monkeypatch, [{"pagina": 459, "valore": "999-999-9", "corretto": "1", "decisione": "x"}])
    with pytest.raises(ValueError):
        ac.correggi({"elementi": [{"tipo": "tabella", "pagina": 459, "celle": TESTA}]})


def test_correzione_di_altre_pagine_ignorata(monkeypatch):
    _con_correzioni(monkeypatch, [{"pagina": 459, "valore": "231-945-8", "corretto": "231-954-8", "decisione": "D7"}])
    assert ac.correggi({"elementi": [{"tipo": "tabella", "pagina": 465, "celle": TESTA}]}) == []
