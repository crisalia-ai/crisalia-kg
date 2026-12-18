"""Tests for `parser.costruisci`, `parser.config`, `parser.controlli`."""

import json

from parser import costruisci as c
from parser.config import carica
from parser.controlli import Esito


def _fallito(dettagli=None):
    return [Esito(c.COMPLETEZZA_GREZZA, False, ["3 caratteri persi"], dettagli or {})]


def _riuscito():
    return [Esito(c.COMPLETEZZA_GREZZA, True, [], {})]


def _senza_effetti(monkeypatch):
    for nome in ("partizioni_senza_contenuto", "allegati_dal_pdf_usati", "figure"):
        monkeypatch.setattr(c, nome, lambda *a, **k: None)


def test_costruisci_esce_con_1_se_un_atto_e_bloccato(tmp_path, monkeypatch):
    atto = carica()["atti"][0]["id"]
    _senza_effetti(monkeypatch)
    monkeypatch.setattr(c, "fonti_completezza", lambda **k: {})
    monkeypatch.setattr(c, "leggi_atto", lambda a: {"id": atto, "_interno": {"dubbi": []}})
    monkeypatch.setattr(c, "valida", lambda d: [])
    monkeypatch.setattr(c, "pacchetto", lambda d: {"id": atto})
    monkeypatch.setattr(c, "in_markdown", lambda p: "")
    monkeypatch.setattr(c, "scansiona", lambda out: [])
    monkeypatch.setattr(c, "esegui_controlli", lambda d, f: _fallito({"riassunto": "3 caratteri persi in 1 tratti"}))
    assert c.costruisci(tmp_path / "fallito", ids=[atto]) == 1
    esiti = json.loads((tmp_path / "fallito_interno" / "esiti.json").read_text(encoding="utf-8"))
    assert esiti[atto]["bloccato"] == "3 caratteri persi in 1 tratti"
    monkeypatch.setattr(c, "esegui_controlli", lambda d, f: _riuscito())
    assert c.costruisci(tmp_path / "riuscito", ids=[atto]) == 0
    assert (
        "bloccato" not in json.loads((tmp_path / "riuscito_interno" / "esiti.json").read_text(encoding="utf-8"))[atto]
    )
