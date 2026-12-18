"""Tests for `parser.punti_allegati`."""

import pytest


def test_chiave():
    from parser.punti_allegati import chiave

    assert chiave("massimo 20 unita'.") == chiave("massimo 20 unità.")
    assert chiave("dei “formandi” da") == chiave('dei "formandi" da')


def test_correzione_dalla_gazzetta(monkeypatch, tmp_path):
    import hashlib

    from parser import punti_allegati as P

    class Pagina:
        def get_textpage(self):
            return self

        def get_text_range(self):
            return "Sono destinatari: a) lavoratori; b) operatori; c) altre figure."

    monkeypatch.setattr("pypdfium2.PdfDocument", lambda f: [Pagina()])
    pdf = tmp_path / "gu.pdf"
    pdf.write_bytes(b"gu")
    monkeypatch.setattr("parser.config.percorso", lambda r: tmp_path)
    voce = {
        "atto": "x",
        "allegato": "21",
        "edizione": "p. 1",
        "gazzetta": {
            "radice": "gazzetta_pdf",
            "file": "gu.pdf",
            "sha256": hashlib.sha256(b"gu").hexdigest(),
            "pagine": [1],
            "descrizione": "GU",
        },
        "paragrafi": [
            {"akn": "a) lavoratori; b)", "modifiche": [["; b)", ";"]]},
            {"akn": "c) operatori; d)", "modifiche": [["c) operatori", "b) operatori"], ["; d)", ";"]]},
        ],
    }
    monkeypatch.setattr(P, "carica", lambda: {"correzioni_dalla_gazzetta": [voce]})
    al = {
        "tipo": "allegato",
        "num": "XXI",
        "figli": [
            {"tipo": "paragrafo", "testo": "a) lavoratori; b)"},
            {"tipo": "paragrafo", "testo": "c) operatori; d)"},
        ],
    }
    P.dalla_gazzetta(al, "x")
    assert [n["testo"] for n in al["figli"]] == ["a) lavoratori;", "b) operatori;"]
    assert al["figli"][1]["_dalla_gazzetta"]["testo_akn"] == "c) operatori; d)"
    voce["paragrafi"] = [{"akn": "b) operatori;", "modifiche": [["b) operatori", "z) operatori"]]}]
    with pytest.raises(ValueError):
        P.dalla_gazzetta(al, "x")
