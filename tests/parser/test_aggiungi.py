"""Tests for `parser.config`."""

import pytest
import yaml


def _registro(tmp_path, monkeypatch, voci):
    from parser import config

    cfg = yaml.safe_load((config.RADICE / "configs" / "parser.yaml").read_text(encoding="utf-8"))
    agg = tmp_path / "atti_aggiunti.yaml"
    agg.write_text("# prova\n" + yaml.safe_dump({"atti": voci}), encoding="utf-8")
    cfg["percorsi"]["registro_aggiunti"] = str(agg)
    cfg["percorsi"]["fonti_aggiunte"] = str(tmp_path / "fonti")
    f = tmp_path / "parser.yaml"
    f.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    monkeypatch.setenv("KG_PARSER_CONFIG", str(f))
    config.carica.cache_clear()
    return agg


@pytest.fixture(autouse=True)
def _pulisci():
    from parser import config

    yield
    config.carica.cache_clear()


def test_registro_unito_e_id_ripetuti(tmp_path, monkeypatch):
    from parser.config import carica

    voce = {
        "id": "dpr-2011-151",
        "estremi": {"tipo": "dpr", "numero": 151, "anno": 2011, "data": "2011-08-01", "titolo": "t"},
        "sorgente": "akn",
    }
    _registro(tmp_path, monkeypatch, [voce])
    ids = [a["id"] for a in carica()["atti"]]
    assert ids[-1] == "dpr-2011-151" and len(ids) == 49
    _registro(tmp_path, monkeypatch, [voce, voce])
    with pytest.raises(ValueError, match="id ripetuti"):
        carica()


def test_registro_senza_atti(tmp_path, monkeypatch):
    from parser.config import carica

    agg = _registro(tmp_path, monkeypatch, [])
    agg.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="chiave «atti»"):
        carica()


GU_DM_37 = __import__("os").path.join(
    __import__("os").environ.get("GAZZETTA_PDF_DIR", "gazzetta_pdf"), "gu_sg_2008_061_20080312.pdf"
)
