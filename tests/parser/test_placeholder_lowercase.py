"""Tests for `parser.config`."""

import re

from parser.config import carica


def test_segnaposto_con_la_l_minuscola():
    rx = carica()["abrogazione"]["segnaposto_partizione"]
    assert re.fullmatch(rx, "LA L. 27 DICEMBRE 2006, N. 296 HA CONFERMATO l'ABROGAZIONE DELLA PRESENTE LETTERA.")
    assert re.fullmatch(rx, "IL D.LGS. 9 APRILE 2008, N. 81 HA CONFERMATO l’ABROGAZIONE DEL PRESENTE ARTICOLO")
    assert re.fullmatch(rx, "LA L. 27 DICEMBRE 2006, N. 296 HA CONFERMATO L'ABROGAZIONE DELLA PRESENTE LETTERA.")
    assert not re.fullmatch(rx, "la legge ha confermato l'abrogazione del presente articolo")
    assert not re.fullmatch(rx, "IL D.LGS. 9 APRILE 2008, N. 81 HA CONFERMATO l'abrogazione del presente articolo")


def test_frammento_con_la_l_minuscola():
    rx = re.compile(carica()["abrogazione"]["frammento"])
    t = "Testo vigente del comma. IL D.LGS. 24 MARZO 2025, N. 33 HA CONFERMATO l'ABROGAZIONE DEL PRESENTE PERIODO."
    m = rx.search(t)
    assert (
        m and m.group(0).strip() == "IL D.LGS. 24 MARZO 2025, N. 33 HA CONFERMATO l'ABROGAZIONE DEL PRESENTE PERIODO."
    )
    assert rx.search("Testo. LA L. 27 DICEMBRE 2006, N. 296 HA CONFERMATO l’ABROGAZIONE DELLA PRESENTE PAROLA.")
    assert not rx.search("La legge n. 33 ha confermato l'abrogazione del presente periodo.")
