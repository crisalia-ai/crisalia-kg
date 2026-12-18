"""Loads the annex configuration."""

import os

import yaml

_RADICE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_CHIAVI = {
    "date_annessi": ("regola_d5", "soglia_versione_tardiva_giorni"),
    "allegati_testo": ("soglia_leggibile_parole", "soglia_rinvio_parole", "parola_minimo_lettere"),
}


def percorso():
    return os.environ.get("KG_ALLEGATI_CONFIG") or os.path.join(_RADICE, "configs", "annexes.yaml")


def carica(path=None):
    with open(path or percorso(), encoding="utf-8") as f:
        c = yaml.safe_load(f)
    for sez, chiavi in _CHIAVI.items():
        for k in chiavi:
            if sez not in c or k not in c[sez]:
                raise KeyError("configs/annexes.yaml: manca %s.%s" % (sez, k))
    return c
