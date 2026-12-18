"""Tests for `parser.punti_allegati`."""


def _piano(righe):
    from parser.punti_allegati import piano

    return piano([("paragrafo", r) for r in righe])


def test_titolo_incollato_al_punto_prima():
    from parser.punti_allegati import _tutte

    r, an, _ = _piano(
        [
            "1. AMBIENTI",
            "1.7 Scale",
            "1.7.3. I parapetti devono essere alti. 1.8 Posti di lavoro esterni",
            "1.8.1. I posti di lavoro all'aperto.",
        ]
    )
    u = {x.chiave: x for x in _tutte(r)}
    assert u["pt-1-7-3"].testo == "I parapetti devono essere alti."
    assert (u["pt-1-8"].implicito, u["pt-1-8"].etichetta, u["pt-1-8"].rubrica) == (
        False,
        "1.8",
        "Posti di lavoro esterni",
    )
    assert [a["tipo"] for a in an].count("titolo incollato") == 1


def test_paragrafo_titolo_prima_del_punto():
    from parser.punti_allegati import _tutte

    r, an, _ = _piano(
        [
            "3. Sollevamento",
            "3.2 Persone",
            "4 Disposizioni per determinate attrezzature",
            "4.1. Le attrezzature.",
            "4.1.1. Testo.",
        ]
    )
    u = {x.chiave: x for x in _tutte(r)}
    assert (u["pt-4"].implicito, u["pt-4"].etichetta, u["pt-4"].rubrica) == (
        False,
        "4",
        "Disposizioni per determinate attrezzature",
    )
    assert u["pt-3-2"].figli == []


def test_titolo_con_il_punto_finale_resta():
    from parser.punti_allegati import _tutte

    r, _, _ = _piano(["1. Uno", "1.1 Testo.", "2 Prescrizioni per le attrezzature mobili.", "2.1. Testo."])
    assert {x.chiave: x for x in _tutte(r)}["pt-2"].implicito


def test_titolo_di_sezione_su_piu_paragrafi():
    from parser.punti_allegati import _tutte

    r, an, _ = _piano(
        [
            "1. Soggetti",
            "2. Registrazione",
            "Il libretto formativo.",
            "SOGGETTI FORMATORI",
            "DI FORMAZIONE PER LAVORATORI",
            "(art. 116, comma 4)",
            "1. Individuazione dei soggetti",
        ]
    )
    s2 = [x for x in _tutte(r) if x.chiave == "sez-2"][0]
    assert (s2.implicito, s2.rubrica) == (False, "SOGGETTI FORMATORI DI FORMAZIONE PER LAVORATORI")
    pt2 = [x for x in _tutte(r) if x.chiave == "sez-1/pt-2"][0]
    assert pt2.figli == [2]
