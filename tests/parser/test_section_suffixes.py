"""Tests for `parser.punti_allegati`."""

from parser.punti_allegati import _tutte, piano

RIGHE = [
    "Sezione II: Pratiche che comportano l'impiego di materiali contenenti radionuclidi di origine naturale",
    "1. Elenco dei settori industriali di cui all'articolo 20",
    "L'elenco dei settori industriali e' riportato nella tabella II-1.",
    "2. Livelli di esenzione in termini di concentrazione di attivita'",
    "Sono fissati i livelli della tabella II-2.",
    "Sezione II-bis: attivita' lavorative che comportano l'esposizione all'attivita' cosmica",
    "1. Attivita' lavorative di cui all'articolo 28",
    "Le attivita' lavorative che possono comportare esposizioni significative.",
    "2. Modalita' di valutazione della dose efficace",
    "Nel caso in cui vengano effettuati voli a quote inferiori.",
    "Sezione II-ter: radiazioni gamma emesse da materiali da costruzione",
    "1. Livello di riferimento di cui all'articolo 29",
    "Il livello di riferimento e' fissato in 1 mSv.",
    "2. Elenco dei materiali da costruzione",
]


def _piano(righe, corr=None):
    return piano([("paragrafo", r) for r in righe], corr)


def test_sezioni_con_suffisso_latino_hanno_id_distinti():
    radice, anomalie, _ = _piano(RIGHE)
    assert not [a for a in anomalie if a["tipo"] == "duplicato"]
    sezioni = [u.num for u in _tutte(radice) if u.tipo == "sezione"]
    assert sezioni == ["II", "II-bis", "II-ter"]
    chiavi = [u.chiave for u in _tutte(radice)]
    assert "sez-2/pt-1" in chiavi and "sez-2-bis/pt-1" in chiavi and "sez-2-ter/pt-1" in chiavi
    assert "sez-2-bis/pt-2" in chiavi and "sez-2-ter/pt-2" in chiavi


def test_sezione_senza_suffisso_non_cambia():
    radice, anomalie, _ = _piano(
        ["Sezione I - Esposizione", "1. Livelli", "Testo.", "Sezione II: Pratiche", "1. Elenco", "Testo."]
    )
    assert not [a for a in anomalie if a["tipo"] == "duplicato"]
    assert [u.chiave for u in _tutte(radice) if u.tipo == "sezione"] == ["sez-1", "sez-2"]


def test_voce_di_elenco_in_numeri_romani_con_correzione_dichiarata():
    righe = RIGHE + [
        "I. Materiali naturali:",
        "a) Alum-shale;",
        "II. Materiali che incorporano residui dalle industrie",
        "ceneri volanti;",
        "3. Radionuclidi per cui devono essere misurate le concentrazioni",
    ]
    corr = [
        {"atto": "x", "allegato": "II", "paragrafo": p, "tipo": "testo", "prova": "GU 12-8-2020, SO 29, pp. 134-135"}
        for p in ("I. Materiali naturali", "II. Materiali che incorporano residui")
    ]
    radice, anomalie, usate = piano([("paragrafo", r) for r in righe], corr)
    assert not [a for a in anomalie if a["tipo"] == "duplicato"]
    assert "sez-2-ter/pt-3" in [u.chiave for u in _tutte(radice)]
    assert len(usate) == 2
