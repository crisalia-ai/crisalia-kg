"""Tests for `parser.lettori`."""

from parser.lettori import allegati_ocr as ao


def test_abbina_righe_e_riquadri():
    righe_a = [
        {"testo": "Eeff irradianza efficace", "bbox": [100, 100, 900, 130]},
        {"testo": "H esposizione radiante", "bbox": [100, 150, 900, 180]},
        {"testo": "solo Tesseract", "bbox": [100, 300, 400, 330]},
    ]
    riquadri_b = [
        {"testo": "irradianza efficace", "bbox": [300, 102, 900, 128]},
        {"testo": "Eeff", "bbox": [100, 104, 160, 132]},
        {"testo": "H esposizione radianti", "bbox": [100, 151, 900, 179]},
        {"testo": "λ", "bbox": [100, 220, 120, 250]},
    ]
    out = ao.abbina(righe_a, riquadri_b, 0.5)
    per = {r["tesseract"]: r for r in out}
    assert per["Eeff irradianza efficace"]["rapidocr"] == "Eeff irradianza efficace"
    assert per["Eeff irradianza efficace"]["concorde"]
    assert not per["H esposizione radiante"]["concorde"]
    assert per["solo Tesseract"]["rapidocr"] is None and not per["solo Tesseract"]["concorde"]
    assert per[None]["rapidocr"] == "λ" and not per[None]["concorde"]
    assert [r["bbox"][1] for r in out] == sorted(r["bbox"][1] for r in out)


def test_riquadro_senza_sovrapposizione_orizzontale_non_va_alla_riga():
    righe_a = [{"testo": "a sinistra", "bbox": [0, 0, 100, 30]}]
    out = ao.abbina(righe_a, [{"testo": "a destra", "bbox": [500, 0, 600, 30]}], 0.5)
    assert len(out) == 2 and not any(r["concorde"] for r in out)


def test_confrontabile():
    assert ao.confrontabile("dell’ irradianza") == ao.confrontabile("dell'irradianza")
    assert ao.confrontabile("[W m-2]") != ao.confrontabile("[W m?]")


def test_riga_di_a_su_piu_righe_fisiche():
    righe_a = [{"testo": "307 E=3 308 H=400", "bbox": [0, 0, 900, 100]}]
    riquadri_b = [{"testo": "307", "bbox": [0, 0, 100, 40]}, {"testo": "308", "bbox": [0, 60, 100, 100]}]
    out = ao.abbina(righe_a, riquadri_b, 0.5)
    assert out[0]["piu_righe"]
    out = ao.abbina(righe_a, riquadri_b[:1], 0.5)
    assert not out[0]["piu_righe"]


def test_righe_dell_edizione_e_richiami():
    righe = [
        {"tesseract": "ALLEGATO XXXVII", "rapidocr": "ALLEGATO XXXVII"},
        {"tesseract": "testo", "rapidocr": "testo"},
        {"tesseract": "Richiami all’Allegato XXXVII, parte I:", "rapidocr": "Richiami all'Allegato XXXVII, parte I:"},
        {"tesseract": "- Art. 215, co. 1", "rapidocr": "- Art. 215, co. 1"},
        {"tesseract": None, "rapidocr": "D.Igs. 9 Aprile 2008, n. 81 - Allegati Pagina 145 di 186"},
    ]
    tenute, tolte = ao.togli_righe_edizione(righe)
    assert [r["tesseract"] for r in tenute] == ["testo"] and len(tolte) == 4
