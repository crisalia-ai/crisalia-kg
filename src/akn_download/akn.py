"""Downloads the AKN text of a single act from Normattiva."""

from __future__ import annotations

import time

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
NS_AKN_URI = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
NS_AKN = "{" + NS_AKN_URI + "}"


def scarica_akn(
    codice: str, data_gu: str, vigenza: str, session: requests.Session, logger=None, attesa: int = 10
) -> bytes | None:
    y, m, d = data_gu[:10].split("-")
    eli = f"https://www.normattiva.it/eli/id/{y}/{m}/{d}/{codice}/CONSOLIDATED"
    for tentativo in (1, 2):
        try:
            session.get(eli, timeout=40)
            r = session.get(
                "https://www.normattiva.it/do/atto/caricaAKN",
                params={"dataGU": f"{y}{m}{d}", "codiceRedaz": codice, "dataVigenza": vigenza},
                timeout=90,
            )
            if r.status_code == 200 and r.content.lstrip().startswith(b"<?xml"):
                return r.content
            msg = f"AKN tentativo {tentativo}: risposta non XML ({r.status_code}, {len(r.content)} byte) — attendo"
        except requests.RequestException as e:
            msg = f"AKN tentativo {tentativo}: errore rete {e}"
        if logger:
            logger.warning(msg)
        time.sleep(attesa * tentativo)
    return None
