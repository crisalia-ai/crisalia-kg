"""Tests for `parser.completezza_grezza`."""

from parser.completezza_grezza import Registro, Unita


def _reg(voci, punti):
    unita = []
    for riga, dove in voci:
        u = Unita(riga, "apparato_normattiva", "scartato", dove)
        u.voce = {"dove": dove}
        unita.append(u)
    return Registro(unita, True, punto=lambda un: punti[un.dove], A="x" * 400, g=None), unita


def test_la_voce_con_il_punto_piu_stretto_prende_la_sua_occorrenza():
    reg, (comma, lettera) = _reg(
        [("38", "co-569"), ("38", "co-569/lett-d")], {"co-569": (100, 300), "co-569/lett-d": (250, 300)}
    )
    assert reg.prendi("38", 290) is lettera
    assert reg.prendi("38", 120) is comma
    assert reg.prendi("38", 130) is None


def test_nell_ordine_inverso_il_risultato_e_lo_stesso():
    reg, (comma, lettera) = _reg(
        [("38", "co-569"), ("38", "co-569/lett-d")], {"co-569": (100, 300), "co-569/lett-d": (250, 300)}
    )
    assert reg.prendi("38", 120) is comma
    assert reg.prendi("38", 290) is lettera


def test_con_una_sola_voce_il_cui_punto_contiene_l_occorrenza_non_cambia_niente():
    reg, (comma, altra) = _reg([("38", "co-569"), ("38", "co-9")], {"co-569": (100, 300), "co-9": (500, 520)})
    assert reg.prendi("38", 150) is comma
