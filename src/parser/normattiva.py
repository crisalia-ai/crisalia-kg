"""Access to Normattiva with an on-disk cache; the AKN reader reads only from the cache."""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path

if __package__ in (None, ""):
    sys.path[0] = str(Path(__file__).resolve().parents[1])

from parser.config import RADICE, carica, percorso

NS = "{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}"
log = logging.getLogger("parser.normattiva")


class DatoMancante(RuntimeError):
    pass


def registro() -> dict:
    return {a["id"]: a for a in carica()["atti"]}


def segnaposto_rx():
    return re.compile(carica()["abrogazione"]["segnaposto"])


def giorno_prima(aaaammgg: str) -> str:
    return (datetime.strptime(aaaammgg, "%Y%m%d").date() - timedelta(days=1)).strftime("%Y%m%d")


class Fonte:
    def __init__(self, rete: bool = False):
        self.rete = rete
        self.cartella = percorso("akn_cache")
        self.cartella.mkdir(parents=True, exist_ok=True)
        self._indice_file = self.cartella / "indice.json"
        self.indice = json.loads(self._indice_file.read_text(encoding="utf-8")) if self._indice_file.exists() else {}
        self._client = None
        self._sessione = None

    def _nc(self):
        if self._client is None:
            sys.path.insert(0, str(RADICE / "src"))
            import yaml
            from normattiva.normattiva_client import NormattivaClient

            ncfg = yaml.safe_load((RADICE / "configs" / "hpc.yaml").read_text(encoding="utf-8"))["normattiva"]
            self._client = NormattivaClient(ncfg, log)
        return self._client

    def _pausa(self):
        time.sleep(float(carica()["normattiva"]["pausa_secondi"]))

    def _salva_indice(self):
        self._indice_file.write_text(json.dumps(self.indice, ensure_ascii=False, indent=1), encoding="utf-8")

    def risolvi(self, atto: dict) -> dict:
        voce = self.indice.get(atto["id"])
        if voce and voce.get("codice"):
            return voce
        if not self.rete:
            raise DatoMancante("atto %s non risolto in cache: lanciare il prelievo" % atto["id"])
        e = atto["estremi"]
        den = atto.get("denominazione_normattiva") or carica()["normattiva"]["denominazioni"][e["tipo"]]
        ric = self._nc().ricerca_avanzata(den, int(e["numero"]), int(e["anno"]))
        self._pausa()
        lista = (ric.get("response") or {}).get("listaAtti") or []
        esatti = [
            a
            for a in lista
            if str(a.get("numeroProvvedimento")) == str(e["numero"])
            and str(a.get("annoProvvedimento")) == str(e["anno"])
            and (not e.get("data") or str(a.get("dataEmanazione") or "")[:10] == e["data"])
        ]
        distinti = {(a.get("codiceRedazionale"), str(a.get("dataGU"))[:10]) for a in esatti}
        if len(distinti) != 1:
            raise RuntimeError(
                "atto %s: %d risultati esatti per %s %s/%s" % (atto["id"], len(distinti), den, e["numero"], e["anno"])
            )
        codice, gu = distinti.pop()
        self.indice[atto["id"]] = {"codice": codice, "data_gu": gu, "denominazione": den}
        self._salva_indice()
        return self.indice[atto["id"]]

    def _file_akn(self, codice: str, vigenza: str) -> Path:
        return self.cartella / ("%s_%s.xml" % (codice, vigenza))

    def file_akn(self, codice: str, vigenza: str) -> Path:
        return self._file_akn(codice, vigenza)

    def akn(self, atto_id: str, vigenza: str | None = None) -> tuple[bytes, str]:
        voce = self.indice.get(atto_id) or {}
        if vigenza is None:
            vigenza = voce.get("corrente")
            if not vigenza:
                if not self.rete:
                    raise DatoMancante("atto %s: versione corrente non in cache" % atto_id)
                vigenza = date.today().strftime("%Y%m%d")
        f = self._file_akn(voce["codice"], vigenza)
        if not f.exists():
            if not self.rete:
                raise DatoMancante("AKN %s alla vigenza %s non in cache" % (atto_id, vigenza))
            import requests

            sys.path.insert(0, str(RADICE / "src"))
            from akn_download import akn as akn_rete

            if self._sessione is None:
                self._sessione = requests.Session()
                self._sessione.headers["User-Agent"] = akn_rete.UA
            xml = akn_rete.scarica_akn(voce["codice"], voce["data_gu"], vigenza, self._sessione, logger=log)
            self._pausa()
            if not xml:
                raise RuntimeError("AKN %s alla vigenza %s non scaricato" % (atto_id, vigenza))
            f.write_bytes(xml)
        return f.read_bytes(), vigenza

    def _file_date(self, codice: str) -> Path:
        return self.cartella / ("%s_inizio_vigenza_articoli.json" % codice)

    def inizio_vigenza(self, atto_id: str, numero: str) -> str | None:
        voce = self.indice[atto_id]
        f = self._file_date(voce["codice"])
        date_ = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        if numero in date_:
            return date_[numero]
        if not numero.isdigit():
            return None
        if not self.rete:
            raise DatoMancante("inizio vigenza art. %s di %s non in cache" % (numero, atto_id))
        stato, d = self._nc()._request(
            "POST",
            "/api/v1/atto/dettaglio-atto",
            {"codiceRedazionale": voce["codice"], "dataGU": voce["data_gu"], "idArticolo": int(numero)},
        )
        self._pausa()
        a = ((d or {}).get("data") or {}).get("atto") or {}
        html = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", a.get("articoloHtml") or ""))
        valore = a.get("articoloDataInizioVigenza")
        if stato != 200 or not valore or not re.search(r"\bArt\.?\s*%s\b" % re.escape(numero), html):
            raise RuntimeError("dettaglio art. %s di %s: risposta non valida (%s)" % (numero, atto_id, html[:80]))
        date_[numero] = valore
        f.write_text(json.dumps(date_, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        return valore

    def _file_risalite(self, codice: str) -> Path:
        return self.cartella / ("%s_abrogazioni_risalite.json" % codice)

    def risali(self, atto_id: str, numero: str, fino_a: str) -> str | None:
        voce = self.indice[atto_id]
        f = self._file_risalite(voce["codice"])
        fatti = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        if numero in fatti:
            return fatti[numero]
        from parser.schema import norm_num

        rx = segnaposto_rx()

        def stato(vig):
            try:
                root = ET.fromstring(self.akn(atto_id, vig)[0])
            except RuntimeError:
                return False, None
            espr = root.find(".//%sFRBRExpression/%sFRBRdate" % (NS, NS))
            for art in root.iter(NS + "article"):
                n = art.find(NS + "num")
                try:
                    if norm_num("articolo", "".join(n.itertext()) if n is not None else "") != numero:
                        continue
                except ValueError:
                    continue
                testi = [re.sub(r"\s+", " ", "".join(p.itertext())).strip() for p in art.iter(NS + "p")]
                testi = [t for t in testi if t]
                return (bool(testi) and all(rx.match(t) for t in testi)), espr.get("date") if espr is not None else None
            return None, None

        inizio = voce["data_gu"].replace("-", "")
        lo = datetime.strptime(inizio, "%Y%m%d").date()
        hi = datetime.strptime(fino_a, "%Y%m%d").date()
        seg_hi, _ = stato(hi.strftime("%Y%m%d"))
        if not seg_hi:
            return None
        while (hi - lo).days > 1:
            mezzo = lo + (hi - lo) / 2
            s, _ = stato(mezzo.strftime("%Y%m%d"))
            if s:
                hi = mezzo
            else:
                lo = mezzo
        _, espr = stato(hi.strftime("%Y%m%d"))
        valore = (espr or hi.isoformat()).replace("-", "")
        fatti[numero] = valore
        f.write_text(json.dumps(fatti, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        self.akn(atto_id, giorno_prima(valore))
        return valore


def articoli_con_segnaposto(xml: bytes) -> dict:
    from parser.schema import norm_num

    rx = segnaposto_rx()
    out = {}
    for art in ET.fromstring(xml).iter(NS + "article"):
        num_el = art.find(NS + "num")
        try:
            num = norm_num("articolo", "".join(num_el.itertext()) if num_el is not None else "")
        except ValueError:
            continue
        testi = [re.sub(r"\s+", " ", "".join(p.itertext())).strip() for p in art.iter(NS + "p")]
        testi = [t for t in testi if t]
        segn = [t for t in testi if rx.match(t)]
        if segn:
            out[num] = "articolo" if len(segn) == len(testi) else "comma"
    return out


def preleva(ids: list[str] | None = None):
    fonte = Fonte(rete=True)
    reg = registro()
    for i, atto in reg.items():
        if atto["sorgente"] != "akn" or (ids and i not in ids):
            continue
        voce = fonte.risolvi(atto)
        xml, vig = fonte.akn(i)
        voce["corrente"] = vig
        fonte._salva_indice()
        marcati = articoli_con_segnaposto(xml)
        date_prec = set()
        senza_data = []
        for num in marcati:
            d = fonte.inizio_vigenza(i, num)
            if d:
                date_prec.add(giorno_prima(d))
            else:
                senza_data.append(num)
        for v in sorted(date_prec):
            fonte.akn(i, v)
        voce["versioni_precedenti"] = sorted(date_prec)
        voce["articoli_segnaposto"] = len(marcati)
        voce["segnaposto_senza_data"] = senza_data
        fonte._salva_indice()
        log.info(
            "%s: corrente %s, %d articoli con segnaposto, %d versioni precedenti, senza data %s",
            i,
            vig,
            len(marcati),
            len(date_prec),
            senza_data,
        )


def risali_tutti(ids=None):
    fonte = Fonte(rete=True)
    for i, atto in registro().items():
        if atto["sorgente"] != "akn" or (ids and i not in ids) or i not in fonte.indice:
            continue
        voce = fonte.indice[i]
        for v in voce.get("versioni_precedenti") or []:
            prec = articoli_con_segnaposto(fonte.akn(i, v)[0])
            for num, tipo in prec.items():
                if tipo != "articolo":
                    continue
                d = fonte.inizio_vigenza(i, num)
                if d and giorno_prima(d) == v:
                    r = fonte.risali(i, num, v)
                    log.info("%s art. %s: abrogato dal %s (versione col segnaposto), testo al giorno prima", i, num, r)


def main(argv=None):
    ap = argparse.ArgumentParser(description="prelievo da Normattiva nella cache del parser")
    ap.add_argument("--preleva", action="store_true")
    ap.add_argument("--risali", action="store_true")
    ap.add_argument("--atto", nargs="*")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if a.preleva:
        preleva(a.atto)
    if a.risali:
        risali_tutti(a.atto)
    return 0


if __name__ == "__main__":
    sys.exit(main())
