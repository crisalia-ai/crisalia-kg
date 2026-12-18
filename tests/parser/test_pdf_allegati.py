"""Tests for `parser.lettori.pdf_allegati`."""

from parser.lettori.pdf_allegati import _confrontabile, richiami_in_apice, togli_edizione, unisci_righe


def test_unisci_righe_dopo_un_trattino_senza_spazio():
    assert unisci_righe("N,N-\nDimetilacetammide") == "N,N-Dimetilacetammide"
    assert unisci_righe("Monossido di\ncarbonio") == "Monossido di carbonio"
    assert unisci_righe("N,N" + chr(2) + "Dimetilacetammide") == "N,N-Dimetilacetammide"


def test_confrontabile_ignora_spazi_e_apostrofo_tipografico():
    assert _confrontabile("NOME DELL’ELEMENTO\nCHIMICO") == _confrontabile("NOME DELL'ELEMENTO CHIMICO")


def test_richiamo_in_apice_e_nota_dell_edizione():
    corpi = [(12.0, c, 100.0) for c in "ALLEGATO XXXVIII"] + [(8.0, "2", 99.0), (8.0, "9", 99.0)]
    rich = richiami_in_apice(corpi)
    assert rich == {"29"}
    righe = [
        "ALLEGATO XXXVIII29",
        "di cui al titolo IX, capo I",
        "29 Allegato modificato dall'art. 21 del D.Lgs. …",
        "D.lgs. 9 Aprile 2008, n. 81 - Testo Unico sulla salute e sicurezza sul lavoro - Allegati Pagina 153 di 186",
    ]
    tenute, tolte = togli_edizione(righe, rich)
    assert tenute == ["di cui al titolo IX, capo I"]
    assert len(tolte) == 3


def test_apice_dopo_una_minuscola_non_e_un_richiamo():
    corpi = [(10.0, c, 300.0) for c in "mg/m"] + [(6.0, "3", 298.0)]
    assert richiami_in_apice(corpi) == set()
