"""Tests for `parser.lettori`."""

from types import SimpleNamespace

from parser.lettori import pdf_allegati as pa


def _riga(testo, corpi):
    chars, k = [], 0
    for c in testo:
        if c.isspace():
            continue
        size, top = corpi[k] if k < len(corpi) else (10.0, 100.0)
        chars.append({"text": c, "size": size, "top": top})
        k += 1
    return {"text": testo, "chars": chars}


def test_apici_della_riga_esponenti_e_richiami():
    r = _riga("2,0 x 104", [(10.0, 100.0)] * 6 + [(6.5, 99.8)])
    assert pa._apici_della_riga(r) == [(8, 9, "4")]
    r = _riga("(Vm-1)", [(10.0, 100.0)] * 3 + [(6.5, 99.8), (6.5, 99.8), (10.0, 100.0)])
    assert pa._apici_della_riga(r) == [(3, 5, "-1")]
    r = _riga("10 Specificare", [(6.0, 99.8), (6.0, 99.8)] + [(8.0, 100.0)] * 11)
    assert pa._apici_della_riga(r) == [(0, 2, "10")]
    r = _riga("B0", [(10.0, 100.0), (6.5, 102.0)])
    assert pa._apici_della_riga(r) == []


def test_marca_note_ed_esponenti():
    assert pa._marca("Domicilio7", [(9, 10, "7")], "nota") == "Domicilio (7)"
    assert pa._marca("7 Indicare", [(0, 1, "7")], "nota") == "(7) Indicare"
    assert pa._marca("2,0 x 104", [(8, 9, "4")], "esponente") == "2,0 x 10⁴"
    assert pa._marca("(Vm-1)", [(3, 5, "-1")], "esponente") == "(Vm⁻¹)"
    assert pa._marca("68/f1,05", [(4, 8, "1,05")], "esponente") == "68/f¹,⁰⁵"
    assert pa._marca("[Wm-2]", [(4, 5, "2")], "esponente") == "[Wm⁻²]"
    assert pa._marca("1(13)", [(1, 5, "(13)")], "esponente") == "1 (13)"
    assert pa._marca("1 (13)", [(2, 6, "(13)")], "esponente") == "1 (13)"


def test_richiami_in_parentesi_sceglie_il_modo_per_allegato():
    note = [
        {"tipo": "testo", "pagina": 1, "testo": "Domicilio7", "apici": [(9, 10, "7")]},
        {"tipo": "testo", "pagina": 1, "testo": "REPARTO1 E MANSIONE", "apici": [(7, 8, "1")]},
        {"tipo": "testo", "pagina": 1, "testo": "7 Indicare Comune", "apici": [(0, 1, "7")]},
    ]
    el, senza = pa.richiami_in_parentesi(note)
    assert [e["testo"] for e in el] == ["Domicilio (7)", "REPARTO (1) E MANSIONE", "(7) Indicare Comune"]
    assert el[0]["testo_pdf"] == "Domicilio7"
    assert [(r["richiamo"], r["motivo"]) for r in senza] == [("1", "senza la sua nota nell'allegato")]
    seq = [
        {"tipo": "testo", "pagina": 1, "testo": "ACCERTAMENTI13", "apici": [(12, 14, "13")]},
        {"tipo": "testo", "pagina": 1, "testo": "ACCERTAMENTI9", "apici": [(12, 13, "9")]},
        {"tipo": "testo", "pagina": 1, "testo": "9 da non indicare", "apici": [(0, 1, "9")]},
        {"tipo": "testo", "pagina": 1, "testo": "13 Elencare", "apici": [(0, 2, "13")]},
    ]
    _, dubbi = pa.richiami_in_parentesi(seq)
    assert [(r["richiamo"], r["motivo"].split(" (")[0]) for r in dubbi] == [("9", "fuori sequenza")]
    esp = [
        {"tipo": "testo", "pagina": 1, "testo": "20 cm2", "apici": [(5, 6, "2")]},
        {
            "tipo": "tabella",
            "pagina": 1,
            "numero": 1,
            "celle": [["2,0 x 104"]],
            "righe_celle": {(0, 0): [("2,0 x 104", [(8, 9, "4")])]},
        },
    ]
    el, senza = pa.richiami_in_parentesi(esp)
    assert el[0]["testo"] == "20 cm²" and el[1]["celle"] == [["2,0 x 10⁴"]] and senza == []
    assert el[1]["celle_pdf"] == [{"riga": 0, "colonna": 0, "testo_pdf": "2,0 x 104"}]
    assert "righe_celle" not in el[1]


def test_unisci_paragrafi():
    el = [
        {"tipo": "testo", "pagina": 1, "testo": "1. Nella classificazione sono inclusi", "a_capo": True},
        {"tipo": "testo", "pagina": 1, "testo": "soltanto gli agenti.", "a_capo": False},
        {"tipo": "testo", "pagina": 1, "testo": "2. La classificazione", "a_capo": True},
        {"tipo": "testo", "pagina": 1, "testo": "PARASSITI", "a_capo": True},
        {"tipo": "testo", "pagina": 1, "testo": "Parte I - GRANDEZZE", "a_capo": True, "titolo": True},
        {"tipo": "testo", "pagina": 1, "testo": "Le seguenti grandezze", "a_capo": False},
        {"tipo": "testo", "pagina": 1, "testo": "Cognome e Nome", "a_capo": False},
        {"tipo": "testo", "pagina": 1, "testo": "Sesso", "a_capo": False},
    ]
    out = pa.unisci_paragrafi(el)
    assert [e["testo"] for e in out] == [
        "1. Nella classificazione sono inclusi soltanto gli agenti.",
        "2. La classificazione",
        "PARASSITI",
        "Parte I - GRANDEZZE",
        "Le seguenti grandezze",
        "Cognome e Nome",
        "Sesso",
    ]
    el = [
        {
            "tipo": "testo",
            "pagina": 1,
            "testo": "VLE relativi agli effetti sanitari per il campo",
            "a_capo": True,
            "stile": (False, True),
        },
        {
            "tipo": "testo",
            "pagina": 1,
            "testo": "I VLE relativi agli effetti sanitari",
            "a_capo": True,
            "stile": (False, False),
        },
        {"tipo": "testo", "pagina": 1, "testo": "risultati comparabili.", "a_capo": True, "stile": (False, False)},
        {
            "tipo": "testo",
            "pagina": 1,
            "testo": "Nota B1-3: i VA sono intesi",
            "a_capo": False,
            "stile": (False, False),
        },
    ]
    assert len(pa.unisci_paragrafi(el)) == 3
    el = [
        {
            "tipo": "testo",
            "pagina": 1,
            "testo": "frequenze comprese tra 6 GHz e 300",
            "a_capo": True,
            "stile": (False, False),
        },
        {"tipo": "testo", "pagina": 1, "testo": "GHz", "a_capo": False, "stile": (False, True)},
    ]
    assert [e["testo"] for e in pa.unisci_paragrafi(el)] == ["frequenze comprese tra 6 GHz e 300 GHz"]
    assert out[0]["righe_pdf"] == 2 and all("a_capo" not in e and "titolo" not in e for e in out)
    el = [
        {"tipo": "testo", "pagina": 1, "testo": "purché siano state adottate le misure", "a_capo": True},
        {"tipo": "testo", "pagina": 2, "testo": "di prevenzione di cui all'articolo 208.", "a_capo": False},
    ]
    assert [e["testo"] for e in pa.unisci_paragrafi(el)] == [
        "purché siano state adottate le misure di prevenzione di cui all'articolo 208."
    ]
    el.insert(1, {"tipo": "tabella", "pagina": 2, "celle": [["x"]]})
    assert len(pa.unisci_paragrafi(el)) == 3
    el = [
        {"tipo": "testo", "pagina": 9, "testo": "almeno il 50% della superficie del", "a_capo": True},
        {"tipo": "figura", "pagina": 9, "file": "f.png", "didascalia": None},
        {"tipo": "testo", "pagina": 9, "testo": "cartello).", "a_capo": False},
    ]
    out = pa.unisci_paragrafi(el)
    assert [e["tipo"] for e in out] == ["testo", "figura"] and out[0]["testo"].endswith("superficie del cartello).")


def test_riquadri_di_testo():
    prosa = {
        "tipo": "tabella",
        "pagina": 1,
        "top": 10.0,
        "numero": 1,
        "celle": [
            ["NB: Per gli agenti biologici figuranti nel presente elenco, la menzione", ""],
            ["ad altre specie appartenenti a tale genere non specificamente incluse", ""],
            ["", ""],
        ],
    }
    valori = {
        "tipo": "tabella",
        "pagina": 1,
        "top": 20.0,
        "numero": 2,
        "celle": [["VA (E) inferiori per l'intensità del campo elettrico"], ["2,0 x 104"], ["5,0 x 105 /f"]],
    }
    out = pa.riquadri_di_testo([prosa, valori])
    assert [e["tipo"] for e in out] == ["testo", "testo", "tabella"]
    assert pa.unisci_paragrafi(out)[0]["testo"].startswith("NB: Per gli agenti") and pa.unisci_paragrafi(out)[0][
        "testo"
    ].endswith("specificamente incluse")


def _filetto(x0, x1, top, colore=0.0):
    return {
        "x0": x0,
        "x1": x1,
        "top": top,
        "bottom": top + 0.5,
        "width": x1 - x0,
        "height": 0.5,
        "non_stroking_color": colore,
    }


def _separatore(x, top, bottom):
    return {
        "x0": x,
        "x1": x + 0.5,
        "top": top,
        "bottom": bottom,
        "width": 0.5,
        "height": bottom - top,
        "non_stroking_color": 0.0,
    }


def test_bordi_laterali():
    r = []
    for y in (100, 112, 124):
        r += [_filetto(85, 194, y), _filetto(194, 498, y)]
    r += [_separatore(194, 100, 112), _separatore(194, 112, 124)]
    r += [_filetto(120, 160, 140, colore=(0.0, 0.0, 1.0))]
    for y in (200, 212, 224):
        r.append(_filetto(84.3, 498, y))
    r += [_separatore(300, 200, 212), _separatore(300, 212, 224)]
    b = pa.bordi_laterali(SimpleNamespace(rects=r))
    assert [(round(x["x0"], 1), x["top"], round(x["bottom"], 1)) for x in b] == [
        (85, 100, 125.5),
        (498, 100, 125.5),
        (84.3, 200, 225.5),
        (498, 200, 225.5),
    ]
    assert all(x["object_type"] == "line" for x in b)
    assert pa.bordi_laterali(SimpleNamespace(rects=[_filetto(85, 498, 100), _filetto(85, 498, 112)])) == []


def test_sezioni_dell_edizione_e_segnaposto():
    righe = [
        "ALLEGATO VII",
        "VERIFICHE DI ATTREZZATURE",
        "testo dell'allegato",
        "DECRETI ATTUATIVI",
        "• Decreto interministeriale 11 APRILE 2011",
        "CIRCOLARI",
        "• Circolare n. 11/2012",
    ]
    tenute, tolte = pa.togli_edizione(righe, set(), note=True, apici=set())
    assert tenute == ["testo dell'allegato"] and "• Circolare n. 11/2012" in tolte
    tenute, _ = pa.togli_edizione(
        ["ALLEGATO 3A", "CONTENUTI", "DATA", "….riga e nota soppresse …19", "NOTE:"], set(), note=True, apici=set()
    )
    assert tenute == ["DATA", "NOTE:"]
    tenute, tolte = pa.togli_edizione(
        ["testo", "19 Riga e nota 13 soppresse dall'art. 1, comma 1"], set(), note=True, apici={"19"}, piccole={1}
    )
    assert tenute == ["testo"] and len(tolte) == 1
    righe = ["2 condizioni in vigore dal 2020", "testo che segue"]
    tenute, tolte = pa.togli_edizione(righe, set(), note=True, apici={"2"}, piccole=set())
    assert tenute == righe and tolte == []
