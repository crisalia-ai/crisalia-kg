"""Tests for `parser.tabelle_caratteri`."""

from parser.tabelle_caratteri import _nel_testo, _parole, voci

GRIGLIA = """+----------------------------+--------------------------------------+
|                            |      B. Livelli di contenimento      |
|A. Misure di contenimento   +---------+-------------+--------------+
|                            |2        |3            |4             |
+----------------------------+---------+-------------+--------------+
|Luogo di lavoro                                                    |
+----------------------------+---------+-------------+--------------+
|3. Il materiale infetto,    |         |Sì, in caso  |              |
|deve essere manipolato in   |Se del   |di infe-     |              |
|cabine di sicurezza         |caso     |zione aerea  |Sì            |
+----------------------------+---------+-------------+--------------+""".split("\n")

BARRE = """=====================================================================
                  |                  | Modalità di      |
Elementi          | Tipo di verifica | verifica         | Misura adottata
=====================================================================
                  |                  |                  |Se non esiste il
                  |Controllo         |                  |libretto, il
                  |esistenza del     |Visivo            |ponteggio non può
                  |--------------------------------------------------------
GENERALE          |Controllo marchio |Visivo            |scartare
---------------------------------------------------------------------
TELAIO            |Controllo         |Visivo            |scartare
---------------------------------------------------------------------""".split("\n")


def test_griglia_con_celle_unite():
    ((t, celle, info),) = voci(GRIGLIA)
    assert t == "tabella" and info["forma"] == "griglia"
    assert celle[0] == ["A. Misure di contenimento", "B. Livelli di contenimento", "", ""]
    assert celle[1] == ["", "2", "3", "4"]
    assert celle[2] == ["Luogo di lavoro", "", "", ""]
    assert celle[3] == [
        "3. Il materiale infetto, deve essere manipolato in cabine di sicurezza",
        "Se del caso",
        "Sì, in caso di infezione aerea",
        "Sì",
    ]
    assert info["parole_riunite"] == ["infezione"] and len(info["bordi"]) == 4


def test_barre_con_la_prima_colonna_unita():
    ((t, celle, info),) = voci(BARRE)
    assert info["forma"] == "barre"
    assert celle[0] == ["Elementi", "Tipo di verifica", "Modalità di verifica", "Misura adottata"]
    assert celle[1] == [
        "GENERALE",
        "Controllo esistenza del",
        "Visivo",
        "Se non esiste il libretto, il ponteggio non può",
    ]
    assert celle[2] == ["", "Controllo marchio", "Visivo", "scartare"]
    assert celle[3] == ["TELAIO", "Controllo", "Visivo", "scartare"]


def test_numerica_con_intestazione_su_due_righe():
    v = voci(
        [
            "Tabella I-1A",
            "Radionuclide Concentrazione Attività",
            "kBq/kg Bq ))",
            "H-3 1,0E+02 1,0E+09",
            "Be-7 1,0E+01 1,0E+07",
            "C-14 1,0E+00 1,0E+07",
            "Testo dopo.",
        ]
    )
    assert v[0] == ("riga", "Tabella I-1A")
    assert v[1][0] == "tabella"
    assert v[1][1][:2] == [["Radionuclide", "Concentrazione", "Attività"], ["", "kBq/kg", "Bq"]]
    assert v[1][1][4] == ["C-14", "1,0E+00", "1,0E+07"] and v[1][2]["intestazione"] == 2
    assert v[2] == ("riga", "Testo dopo.")


def test_numerica_etichette_con_spazio_e_spezzate():
    v = voci(
        ["Testo.", "I -123 1,0E+02 1,0E+07", "Eu-150 (vita", "lunga) 1,0E+03 1,0E+06", "Y -90 1,0E+03 1,0E+05", "Fine."]
    )
    assert v[1][1] == [
        ["I -123", "1,0E+02", "1,0E+07"],
        ["Eu-150 (vita lunga)", "1,0E+03", "1,0E+06"],
        ["Y -90", "1,0E+03", "1,0E+05"],
    ]
    assert [x[0] for x in v] == ["riga", "tabella", "riga"]


def test_prosa_non_diventa_intestazione():
    v = voci(
        [
            "La tabella seguente riporta i valori di riferimento per ciascun radionuclide",
            "H-3 1,0E+02 1,0E+09",
            "Be-7 1,0E+01 1,0E+07",
            "C-14 1,0E+00 1,0E+07",
        ]
    )
    assert v[0][0] == "riga" and v[1][2]["intestazione"] == 0


def test_numerica_falsi_positivi():
    for rr in (
        [
            "- mediante una struttura atta ad impedire il ribaltamento del",
            "carrello elevatore, -",
            "- mediante una cabina, -",
            "- mediante un sistema di trattenuta, -",
        ],
        ["secondo le modalità dell'articolo 18", "fatto salvo quanto previsto dal comma 2", "e dal paragrafo 3"],
        ["Allegato 1", "Tabella 2", "Punto 3"],
        ["a) per l'anno 2008", "b) per l'anno 2009", "c) per l'anno 2010"],
    ):
        assert all(x[0] == "riga" for x in voci(rr)), rr


def test_numerica_righe_a_barre_escluse():
    rr = ["Un (kV) | D (m)", "<=1 | 3", "1<Un<=30 | 3,5", "30<Un<=132 | 5"]
    assert all(x[0] == "riga" for x in voci(rr))


def test_numerica_marcatori_e_etichette_su_due_righe():
    v = voci(
        [
            "Testo.",
            "H-3 1,0E+02 1,0E+09",
            "((Tc-97 1,0E+02 1,0E+07))",
            "Eu-150 (vita",
            "lunga) 1,0E+00 1,0E+04",
            "U arricchito",
            "=< 20% 1,0E+00 1,0E+03",
            "C-14 1,0E+00 1,0E+07",
            "Fine.",
        ]
    )
    assert [x[0] for x in v] == ["riga", "tabella", "riga"]
    assert v[1][1] == [
        ["H-3", "1,0E+02", "1,0E+09"],
        ["Tc-97", "1,0E+02", "1,0E+07"],
        ["Eu-150 (vita lunga)", "1,0E+00", "1,0E+04"],
        ["U arricchito =< 20%", "1,0E+00", "1,0E+03"],
        ["C-14", "1,0E+00", "1,0E+07"],
    ]


def test_numerica_colonna_di_interi_lunga():
    rr = ["Testo."] + ["X-%d %d" % (k, k % 3 + 1) for k in range(8)] + ["Fine."]
    v = voci(rr)
    assert [x[0] for x in v] == ["riga", "tabella", "riga"] and len(v[1][1]) == 8


def test_numerica_intestazione_sopra_le_colonne_dei_valori():
    v = voci(["Tabella I-1B", "Concentrazione", "radionuclide kBq/kg", "H-3 1,5", "Be-7 1", "C-14 0,1"])
    assert v[1][1][:2] == [["", "Concentrazione"], ["radionuclide", "kBq/kg"]]


def test_numerica_prosa_con_punteggiatura_non_e_intestazione():
    v = voci(["Valori limite seguenti:", "H-3 1,0E+02 1,0E+09", "Be-7 1,0E+01 1,0E+07", "C-14 1,0E+00 1,0E+07"])
    assert v[0] == ("riga", "Valori limite seguenti:") and v[1][2]["intestazione"] == 0


def test_seconda_lettura_senza_pdf_e_sha256_diverso(tmp_path, monkeypatch):
    import pytest

    from parser import tabelle_caratteri as tc

    f = tmp_path / "x.pdf"
    f.write_bytes(b"%PDF-1.4 non e' un pdf")
    cfg = dict(tc._cfg())
    cfg["seconda_lettura"] = dict(
        cfg["seconda_lettura"], atti={"y": {"pdf": str(f), "sha256": "0" * 64, "allegati": {"19": [1, 1]}}}
    )
    monkeypatch.setattr(tc, "_cfg", lambda: cfg)
    assert tc.seconda_lettura("z", "all-1", [["a"]], "griglia")["pdf"] is None
    with pytest.raises(ValueError):
        tc.seconda_lettura("y", "all-19/parte-3", [["a"]], "griglia")


def test_non_tabella_resta_testo_con_il_motivo():
    rr = ["=====", "a | b | c", "a b c | d e", "====="]
    v = voci(rr)
    assert [x[0] for x in v] == ["riga", "riga", "riga", "riga", "non_tabella"]
    assert "testo sulla linea di una colonna" in v[-1][1]


def test_barre_ultima_cella_vuota_senza_barra():
    rr = [
        "==================================",
        "          |Controllo |Visivo:",
        "          |efficienza|- Integra |si",
        "          |dei       |del       |",
        "PREFABBRI-|sistemi   |sistema   |",
        "CATI      |          |          |",
        "==================================",
    ]
    ((t, celle, info),) = voci(rr)
    assert celle == [["PREFABBRICATI", "Controllo efficienza dei sistemi", "Visivo: - Integra del sistema", "si"]]


def test_barre_spazio_sulla_colonna_con_testo_dopo():
    rr = ["==============", "un te sto lu| ggg", "a b        | c", "=============="]
    v = voci(rr)
    assert v[-1][0] == "non_tabella"


def test_griglia_barre_senza_angoli_sopra():
    rr = [
        "+--------+-------------+",
        "|        |  Livelli    |",
        "|Misure  +-------------+",
        "|        |2   |3   |4  |",
        "+--------+----+----+---+",
        "|uno     |No  |Sì  |Sì |",
        "+--------+----+----+---+",
    ]
    ((t, celle, info),) = voci(rr)
    assert celle == [["Misure", "Livelli", "", ""], ["", "2", "3", "4"], ["uno", "No", "Sì", "Sì"]]


def test_griglia_testo_fuori_dalle_celle_per_posizione():
    rr = ["+---+----+", "| a | -  |", "+---+----"]
    assert voci(rr)[-1][0] == "non_tabella"


def test_tabella_senza_testo_e_riquadro():
    vuota = ["+-----+-----+", "|     |     |", "+-----+-----+"]
    assert voci(vuota)[-1] == ("non_tabella", "tabella senza testo nelle celle", vuota)
    v = voci(["+----------------------+", "|  NOTA VETTORI AEREI  |", "+----------------------+"])
    assert v[0] == ("riga", "NOTA VETTORI AEREI") and v[1][0] == "riquadro"


def test_trattini_dell_apparato_restano_fuori():
    rr = ["=====", "a  | b", "=====", "-----", "Nota redazionale", "testo della nota"]
    v = voci(rr)
    assert v[0][0] == "tabella" and v[1:] == [
        ("riga", "-----"),
        ("riga", "Nota redazionale"),
        ("riga", "testo della nota"),
    ]
    rr = ["+---+---+", "| a | b |", "+---+---+", "-----", "AGGIORNAMENTO (1)"]
    v = voci(rr)
    assert v[0][0] == "tabella" and v[1] == ("riga", "-----")


def test_nel_testo_con_le_righe_delle_altre_colonne():
    pdf = _parole(
        "3. Il materiale infetto, Se del Sì, in caso di infe-\nzione deve essere manipolato caso HEPA (1) (=9,75mg/m3 )"
    )
    assert _nel_testo(_parole("Il materiale infetto, deve essere manipolato"), pdf, 10)
    assert _nel_testo(_parole("Sì, in caso di infezione"), pdf, 10)
    assert _nel_testo(_parole("HEPA(1)"), pdf, 10)
    assert _nel_testo(_parole("(=9,75 mg/m3)"), pdf, 10)
    assert not _nel_testo(_parole("manipolato deve"), pdf, 10)


def test_griglia_bordo_in_testa_senza_angoli():
    rr = ["==============", "|  a  |  b   |", "+=====+======+", "|  c  |  d   |", "+-----+------+"]
    ((t, celle, info),) = voci(rr)
    assert celle == [["a", "b"], ["c", "d"]] and info["righe_riallineate"] == 1


def test_marcatori_di_normattiva_sul_bordo():
    rr = ["((+-----+-----+", "  |a    |b    |", "  +-----+-----+))"]
    ((t, celle, info),) = voci(rr)
    assert celle == [["a", "b"]]


def test_barre_separazione_corta_chiude_fino_in_fondo():
    rr = [
        "==========================",
        "a     |b     |c",
        "      |------",
        "      |d     |e",
        "==========================",
    ]
    ((t, celle, info),) = voci(rr)
    assert celle == [["a", "b", "c"], ["", "d", "e"]]


def test_griglia_prima_riga_senza_rientro():
    rr = [" +-----+-----+", "      |a    |b    |", "      +-----+-----+"]
    ((t, celle, info),) = voci(rr)
    assert celle == [["a", "b"]] and info["righe_riallineate"] == 1


def test_testo_normale_non_cambia():
    rr = ["1. Il datore di lavoro provvede.", "-----", "AGGIORNAMENTO (1)", "Il D.Lgs. 3 agosto 2009, n. 106"]
    assert voci(rr) == [("riga", r) for r in rr]
