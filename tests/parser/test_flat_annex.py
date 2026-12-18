"""Tests for `parser.punti_allegati`."""

import pytest

from parser import punti_allegati as P

TABELLA = [
    "INDICE DEI SETTORI DI INTERVENTO",
    "10. - Artigiancassa",
    "11. - Interventi nel settore dei trasporti",
    "TABELLA F",
    "10. Artigiancassa.",
    "Legge n. 67 del 1988",
    "2.2.1.2 - Edilizia",
    "universitaria",
    "11. Interventi nel",
    "settore dei trasporti.",
    "2.2.1.2 - Edilizia",
    "universitaria",
    "10. Artigiancassa.",
]
VOCE = {"atto": "legge-x", "allegato": "F", "motivo": "tabella piatta", "prova": "AKN riga 1"}


def _allegato():
    return {"num": "f", "figli": [{"tipo": "paragrafo", "testo": t} for t in TABELLA]}


def _config(monkeypatch, voci):
    reale = dict(P._cfg(), correzioni=[], allegati_piatti=voci)
    monkeypatch.setattr(P, "_cfg", lambda: reale)


def test_senza_dichiarazione_gli_id_duplicati_lasciano_l_allegato_piatto_dichiarato(monkeypatch):
    _config(monkeypatch, [])
    all_, interno = _allegato(), {}
    assert P.applica(all_, "legge-x", interno) is False
    assert [n["testo"] for n in all_["figli"]] == TABELLA
    (voce,) = interno["punti_allegati"]["piatti"]
    assert "N1 correzione 2" in voce["motivo"] and voce["prova"]


def test_allegato_dichiarato_piatto_resta_a_paragrafi_e_dichiara_la_prova(monkeypatch):
    _config(monkeypatch, [VOCE])
    all_, interno = _allegato(), {}
    assert P.applica(all_, "legge-x", interno) is False
    assert [n["testo"] for n in all_["figli"]] == TABELLA and {n["tipo"] for n in all_["figli"]} == {"paragrafo"}
    assert interno["punti_allegati"]["piatti"] == [{"allegato": "f", "motivo": "tabella piatta", "prova": "AKN riga 1"}]


def test_la_dichiarazione_vale_solo_per_l_atto_e_l_allegato_indicati(monkeypatch):
    _config(monkeypatch, [VOCE])
    altro, interno = _allegato(), {}
    assert P.applica(altro, "legge-y", interno) is False
    assert "N1 correzione 2" in interno["punti_allegati"]["piatti"][0]["motivo"]
    assert P.piatti_per("legge-x", "E") == [] and len(P.piatti_per("legge-x", "f")) == 1


def test_la_lista_resta_corta_e_ogni_voce_ha_la_prova(monkeypatch):
    _config(monkeypatch, [dict(VOCE, atto="a%d" % i) for i in range(P.MASSIMO_ALLEGATI_PIATTI + 1)])
    with pytest.raises(ValueError, match="al massimo"):
        P.piatti_per("a0", "F")
    _config(monkeypatch, [{"atto": "legge-x", "allegato": "F", "motivo": "m"}])
    with pytest.raises(ValueError, match="prova"):
        P.piatti_per("legge-x", "F")


def test_la_configurazione_reale_dichiara_le_tabelle_f_e_c_della_388():
    voci = P._cfg()["allegati_piatti"]
    assert [(v["atto"], v["allegato"]) for v in voci] == [
        ("legge-2000-388", "F"),
        ("legge-2000-388", "C"),
        ("dl-2003-269", "1"),
        ("dl-2003-269", "tecnico"),
    ]
    assert "16254" in voci[0]["prova"] and "17445" in voci[0]["prova"] and "sha256" in voci[0]["prova"]
    assert "15420" in voci[1]["prova"] and "14407" in voci[1]["prova"]
    assert (
        P.piatti_per("legge-2000-388", "c")
        and P.piatti_per("legge-2000-388", "f")
        and not P.piatti_per("legge-2000-388", "D")
    )
