"""Tests for `parser.punti_allegati`."""

from collections import Counter

from parser import punti_allegati as P

RIGHE = [
    "Legge n. 549 del 1995:",
    "2.2.1.4 - Agenzia delle entrate - cap. 7240) 100",
    "Funzionamento capp. 2150,",
    "9.1.2.2 - Paesi in via di sviluppo - cap. 1550) 20",
    "Altro testo di prova;",
    "2.2.1.3 - Agenzia nazionale per",
    "la protezione ambientale - cap. 7241) 107",
    "4.1.1.0 - Funzionamento - cap. 3300) 5",
    "2.2.1.6 - Agenzia del demanio cap. 7300) 9",
]


def _parole(allegato):
    out, st = [], list(allegato["figli"])
    while st:
        n = st.pop(0)
        for k in ("etichetta", "rubrica", "testo"):
            if n.get(k):
                out += n[k].split()
        st = n.get("figli", []) + st
    return Counter(out)


def _allegato():
    return {"num": "c", "figli": [{"tipo": "paragrafo", "testo": t} for t in RIGHE]}


def _applica(monkeypatch, piatti):
    reale = dict(P._cfg(), correzioni=[], allegati_piatti=piatti)
    monkeypatch.setattr(P, "_cfg", lambda: reale)
    a = _allegato()
    strutturato = P.applica(a, "legge-x", {})
    return a, strutturato


def test_piatto_e_a_punti_hanno_le_stesse_parole(monkeypatch):
    a_punti, s1 = _applica(monkeypatch, [])
    piatto, s2 = _applica(monkeypatch, [{"atto": "legge-x", "allegato": "C", "motivo": "m", "prova": "p"}])
    assert s1 is True and s2 is False
    assert _parole(a_punti) == _parole(piatto) == Counter(" ".join(RIGHE).split())


def test_a_punti_le_voci_di_una_famiglia_cambiano_ordine_nell_albero(monkeypatch):
    a_punti, _ = _applica(monkeypatch, [])
    ordine = [n["etichetta"] for n in _tutti(a_punti) if n.get("etichetta")]
    sorgente = [r.split()[0] for r in RIGHE if r[0].isdigit()]
    assert sorted(ordine) == sorted(sorgente) and ordine != sorgente


def _tutti(n):
    for f in n.get("figli", []):
        yield f
        yield from _tutti(f)
