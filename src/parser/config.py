"""Loads the parser configuration and appends the register of added acts."""

import os
import sys
from functools import lru_cache
from pathlib import Path

import yaml

RADICE = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=None)
def carica(percorso: str | None = None) -> dict:
    p = Path(percorso or os.environ.get("KG_PARSER_CONFIG") or RADICE / "configs" / "parser.yaml")
    if not p.exists():
        raise FileNotFoundError("configurazione del parser assente: %s" % p)
    cfg = yaml.safe_load(p.read_text(encoding="utf-8"))
    f = Path(cfg["percorsi"]["registro_aggiunti"])
    f = f if f.is_absolute() else RADICE / f
    agg = yaml.safe_load(f.read_text(encoding="utf-8"))
    if not isinstance(agg, dict) or "atti" not in agg:
        raise ValueError("%s: il registro degli aggiunti deve avere la chiave «atti» (anche vuota: «atti: []»)" % f)
    cfg["atti"] = cfg["atti"] + (agg["atti"] or [])
    ids = [a["id"] for a in cfg["atti"]]
    ripetuti = sorted({i for i in ids if ids.count(i) > 1})
    if ripetuti:
        raise ValueError("registro degli atti: id ripetuti %s (configs/parser.yaml e %s)" % (ripetuti, f.name))
    return cfg


def stesso_atto(voce: str, atto_id: str) -> bool:
    if voce == atto_id:
        return True
    alias = carica()["alias_atti"]
    if not isinstance(alias, dict):
        raise ValueError("alias_atti deve essere una mappa {id del parser: id canonico}")
    return alias.get(atto_id) == voce


def percorso(chiave: str) -> Path:
    p = Path(carica()["percorsi"][chiave])
    return p if p.is_absolute() else RADICE / p


class PdfAssente(FileNotFoundError):
    pass


_PDF_ASSENTI: set = set()


def pdf_assente(f) -> None:
    if str(f) not in _PDF_ASSENTI:
        _PDF_ASSENTI.add(str(f))
        print("controllo sul PDF saltato, file assente: %s" % f, file=sys.stderr, flush=True)
