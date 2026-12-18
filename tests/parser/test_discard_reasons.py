"""Tests for `parser.config`, `parser`."""

from parser.config import carica


def test_elenco_chiuso_dei_motivi():
    m = carica()["completezza_grezza"]["motivi_scarto"]
    assert len(m) == len(set(m)) and "segnaposto_abrogazione" in m and "escluso_per_decisione" in m
    assert "attachment_non_letto" not in m and "rubrica_alternativa" not in m


def test_codici_nel_codice_sono_nell_elenco():
    import re
    from pathlib import Path

    import parser

    m = set(carica()["completezza_grezza"]["motivi_scarto"]) | {"attachment_non_letto", "rubrica_alternativa"}
    usati = []
    for f in Path(parser.__file__).parent.rglob("*.py"):
        t = f.read_text(encoding="utf-8")
        for k in re.finditer(r"(?:\b_?scarta|registra_scarto)\(", t):
            if t[k.start() - 4 : k.start()] == "def " or "motivo, dettaglio" in t[k.end() : k.end() + 80]:
                continue
            c = re.search(r'"([a-z]+(?:_[a-z]+)+)"', t[k.end() : k.end() + 400])
            usati.append((f.name, c.group(1) if c else None))
    assert len(usati) >= 18 and all(c in m for _, c in usati), [u for u in usati if u[1] not in m]


def _doc():
    return {
        "id": "x",
        "partizioni": [],
        "_interno": {"dubbi": []},
        "allegati": [
            {
                "id": "x/all-1",
                "tipo": "allegato",
                "num": "1",
                "etichetta": "ALLEGATO I",
                "figli": [
                    {
                        "id": "x/all-1/par-1",
                        "tipo": "paragrafo",
                        "num": "1",
                        "testo": "1 Manutenzione e controllo periodico",
                        "figli": [],
                    },
                    {
                        "id": "x/all-1/par-2",
                        "tipo": "paragrafo",
                        "num": "2",
                        "testo": "Sorveglianza dei presidi",
                        "figli": [],
                    },
                    {"id": "x/all-1/par-3", "tipo": "paragrafo", "num": "3", "testo": "Sorveglianza", "figli": []},
                ],
            }
        ],
    }
