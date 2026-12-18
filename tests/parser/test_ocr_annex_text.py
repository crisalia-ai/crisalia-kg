"""Tests for `parser.schema`, `parser.config`, `parser.lettori` and other modules."""

from pathlib import Path

import jsonschema
import pytest

from parser import schema
from parser.config import carica
from parser.lettori import allegati_ocr as ao
from parser.lettori.akn import LettoreAKN
from parser.struttura import Costruttore

FIX = Path(__file__).parent / "fixture_ocr"
VERSIONI = {"rapidocr": "3.9.1", "torch": "2.12.1+cu126"}
GZ = {"file": "gu_sg_2005_022_so10_20050128.pdf"}
FIGURA = {"pagina": 12, "immagine": "figura_b.png", "sha256": "d" * 64, "dimensioni": [10, 10], "verso": []}


def _voce(lettera):
    return next(
        v
        for v in carica()["aggiungi"]["gazzetta"]["ocr_allegati"]
        if v["atto"] == "dm-2004-329" and v["allegato"] == lettera
    )


def _lettore(monkeypatch, righe, versioni=VERSIONI):
    monkeypatch.setattr(ao, "righe_rapidocr", lambda immagine: list(righe))
    monkeypatch.setattr(ao, "versioni_rapidocr", lambda: dict(versioni))
    L = object.__new__(LettoreAKN)
    L.atto = {"id": "dm-2004-329"}
    L.b = Costruttore("dm-2004-329")
    L.sorgente = []
    L.b.apri_allegato("b", etichetta="Allegato B")
    return L


def test_il_testo_ocr_entra_come_paragrafi_con_lettura_dichiarata(monkeypatch):
    L = _lettore(monkeypatch, ["Tubazioni per liquidi", "Nessuna verifica"])
    L._testo_ocr_gazzetta("b", GZ, [FIGURA])
    allegato = L.b.allegati[0]
    assert [f["testo"] for f in allegato["figli"]] == ["Tubazioni per liquidi", "Nessuna verifica"]
    assert L.sorgente == ["Tubazioni per liquidi", "Nessuna verifica"]
    lettura = allegato["lettura"]
    assert lettura["metodo"] == "ocr_rapidocr"
    assert lettura["motore"]["programma"] == "RapidOCR" and lettura["motore"]["versione"] == "3.9.1"
    assert lettura["motore"]["inferenza"] == "torch 2.12.1+cu126" and len(lettura["motore"]["modelli"]) == 3
    assert lettura["misura"]["parole_esatte_percento"] == 96.28 and "trascrizione" in lettura["misura"]["riferimento"]
    assert lettura["immagine"] == {"sha256": "d" * 64, "pagina": 12, "fonte": "gazzetta_ufficiale"}
    assert (
        allegato["figli"][0]["_prov"]["metodo"] == "ocr_rapidocr"
        and allegato["figli"][0]["_prov"]["fonte"] == "gazzetta_ufficiale"
    )
    validatore = jsonschema.Draft202012Validator(schema._PARTIZIONE["properties"]["lettura"])
    assert not list(validatore.iter_errors(lettura))
    assert list(validatore.iter_errors(dict(lettura, metodo="ocr_tesseract")))
    assert list(validatore.iter_errors({k: v for k, v in lettura.items() if k != "motore"}))


def test_un_allegato_senza_voce_non_cambia(monkeypatch):
    L = _lettore(monkeypatch, ["testo"])
    L.atto = {"id": "dm-2008-37"}
    L._testo_ocr_gazzetta("b", GZ, [FIGURA])
    assert L.b.allegati[0]["figli"] == [] and "lettura" not in L.b.allegati[0] and L.sorgente == []
    L = _lettore(monkeypatch, ["testo"])
    L._testo_ocr_gazzetta("c", GZ, [FIGURA])
    assert "lettura" not in L.b.allegati[0]


def test_versioni_diverse_da_quelle_fissate_fermano_la_lettura(monkeypatch):
    import importlib.metadata as md

    reale = md.version
    monkeypatch.setattr(md, "version", lambda p: "9.9.9" if p in ("rapidocr", "torch") else reale(p))
    with pytest.raises(RuntimeError, match="versioni diverse"):
        ao.versioni_rapidocr()


def test_nessuna_riga_letta_ferma_la_lettura(monkeypatch):
    L = _lettore(monkeypatch, [])
    with pytest.raises(ValueError, match="non ha letto niente"):
        L._testo_ocr_gazzetta("b", GZ, [FIGURA])


def test_la_configurazione_dichiara_gli_allegati_a_e_b_e_i_modelli():
    gc = carica()["aggiungi"]["gazzetta"]
    assert sorted((v["atto"], v["allegato"]) for v in gc["ocr_allegati"]) == [
        ("dm-2004-329", "a"),
        ("dm-2004-329", "b"),
    ]
    assert (
        _voce("a")["misura"]["parole_esatte_percento"] == 98.88
        and _voce("b")["misura"]["parole_esatte_percento"] == 96.28
    )
    assert any("PP-OCRv6_rec_small" in m for m in gc["ocr_modelli"])
