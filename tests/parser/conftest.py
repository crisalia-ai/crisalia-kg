"""Shared test setup: puts src on the import path and defines a valid document fixture."""

import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
if str(RADICE / "src") not in sys.path:
    sys.path.insert(0, str(RADICE / "src"))

import pytest
from aiuti_schema import documento


@pytest.fixture
def doc_valido():
    art = lambda n, figli=(): ("articolo", n, {"etichetta": "Art. %s." % n}, list(figli))
    co = lambda n, t, figli=(): ("comma", n, {"testo": t}, list(figli))
    lett = lambda n, t: ("lettera", n, {"etichetta": "%s)" % n, "testo": t}, [])
    return documento(
        [
            (
                "titolo",
                "I",
                {"rubrica": "Disposizioni generali"},
                [
                    (
                        "capo",
                        "I",
                        {"rubrica": "Campo di applicazione"},
                        [
                            art("1", [co("1", "Le norme si applicano.")]),
                            art("2", [co("1", "Sono escluse:", [lett("a", "prima;"), lett("b", "seconda.")])]),
                            art("2-bis", [co("1", "Articolo aggiunto.")]),
                            art(
                                "3",
                                [co("1", "Primo comma."), co("1-bis", "Comma aggiunto."), co("2", "Secondo comma.")],
                            ),
                        ],
                    ),
                ],
            ),
        ],
        allegati=[
            ("allegato", "I", {"rubrica": "Tabella"}, [("tabella", "1", {"celle": [["a", "b"], ["1", "2"]]}, [])])
        ],
    )
