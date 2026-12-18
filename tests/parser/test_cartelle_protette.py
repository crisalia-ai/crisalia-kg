"""Tests for `parser.costruisci`."""

from parser import costruisci as C


def test_default_protegge_deliverable(monkeypatch, tmp_path):
    monkeypatch.delenv("PROTECTED_OUTPUT_DIRS", raising=False)
    assert C._vietata(tmp_path / "deliverable" / "atti")
    assert not C._vietata(tmp_path / "deliverable_x" / "atti")
    assert not C._vietata(tmp_path / "out")


def test_variabile_elenco_di_cartelle(monkeypatch, tmp_path):
    monkeypatch.setenv("PROTECTED_OUTPUT_DIRS", "consegna::Pacchetto")
    assert C.cartelle_protette() == {"consegna", "Pacchetto"}
    assert C._vietata(tmp_path / "consegna" / "atti")
    assert C._vietata(tmp_path / "a" / "Pacchetto")
    assert not C._vietata(tmp_path / "deliverable")


def test_costruisci_rifiuta_la_cartella_protetta(monkeypatch, tmp_path):
    monkeypatch.setenv("PROTECTED_OUTPUT_DIRS", "protetta")
    out = tmp_path / "protetta" / "pacchetto"
    assert C.costruisci(out) == 2
    assert not (tmp_path / "protetta").exists()
