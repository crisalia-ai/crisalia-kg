"""Tests for `parser.punti_allegati`."""

from parser.punti_allegati import _tutte, piano


def _piano(righe):
    return piano([("paragrafo", r) for r in righe])


def test_il_numero_di_una_legge_a_capo_non_e_una_sezione():
    assert (
        _piano(
            [
                "TABELLA C STANZIAMENTI AUTORIZZATI IN RELAZIONE A DISPOSIZIONI DI LEGGE",
                "DECRETO-LEGGE",
                "N. 59 DEL 1997",
                "LEGGE",
                "N. 49 DEL 1987, STANZIAMENTI",
                "LEGGE",
                "N. 188 DEL 2000: AGENZIA PER",
                "LEGGE",
                "N. 416, RECANTE DISCIPLINA",
            ]
        )
        is None
    )


def test_una_sezione_con_lettera_e_titolo_resta_una_sezione():
    radice, anomalie, _ = _piano(
        ["A. Materiali naturali", "1. Ghiaia", "B. Materiali che incorporano residui", "1. Scorie"]
    )
    assert not [a for a in anomalie if a["tipo"] == "duplicato"]
    assert [u.num for u in _tutte(radice) if u.tipo == "sezione"] == ["A", "B"]
