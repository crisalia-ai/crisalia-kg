"""Client of the Normattiva Open Data API with rate limiting and a lock shared by processes."""

import fcntl
import hashlib
import json
import os
import time
from datetime import datetime

import requests

BASE = "https://api.normattiva.it/t/normattiva.api/bff-opendata/v1"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
FIRMA_WAF = "bloccata dai sistemi di protezione"


class Fermata(RuntimeError):
    pass


class ErroreExport(RuntimeError):
    def __init__(self, msg, tipo, http=None):
        super().__init__(msg)
        self.tipo = tipo
        self.http = http


class Occupato(RuntimeError):
    pass


def sha256_file(p, blocco=1 << 20):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(blocco)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


class Portale:
    def __init__(self, cache_dir, registro, intervallo=5.0, max_invalide=10, blocco="rete_normattiva.lock"):
        self.cache = cache_dir
        os.makedirs(cache_dir, exist_ok=True)
        self.registro = registro
        self.intervallo = float(intervallo)
        self.max_invalide = max_invalide
        self.invalide = 0
        self.ultima = 0.0
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.n_richieste = 0
        self._fd = open(blocco, "a")
        try:
            fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Occupato("un altro job di rete su Normattiva tiene %s" % blocco)

    def _attendi(self):
        a = self.ultima + self.intervallo - time.monotonic()
        if a > 0:
            time.sleep(a)
        return max(a, 0.0)

    def _valida(self, r, corpo_testo):
        if r.status_code in (403, 409, 429) or r.status_code >= 500:
            return False
        if corpo_testo and FIRMA_WAF in corpo_testo:
            return False
        if (
            corpo_testo
            and corpo_testo.lstrip()[:15].lower().startswith(("<!doctype html", "<html"))
            and "Attention Required" in corpo_testo
        ):
            return False
        return True

    def _richiesta(self, metodo, url, corpo=None, **kw):
        att = self._attendi()
        r = self.s.request(metodo, url, json=corpo, timeout=120, **kw)
        self.ultima = time.monotonic()
        self.n_richieste += 1
        testo = None
        if not kw.get("stream"):
            try:
                testo = r.text[:4000] if "json" in r.headers.get("content-type", "") or len(r.content) < 4000 else None
            except Exception:
                testo = None
        ok = self._valida(r, testo)
        self.invalide = 0 if ok else self.invalide + 1
        with open(self.registro, "a", encoding="utf-8") as f:
            f.write(
                "%s\t%.1f\t%s\t%s\t%s\t%s\t%s\n"
                % (
                    datetime.now().isoformat(timespec="seconds"),
                    att,
                    metodo,
                    url.split("bff-opendata/v1")[-1][:80] if "bff-opendata" in url else url[:60],
                    r.status_code,
                    r.headers.get("content-length", len(r.content) if not kw.get("stream") else "stream"),
                    "ok" if ok else "NON_VALIDA",
                )
            )
        if self.invalide > self.max_invalide:
            raise Fermata(
                "%d risposte non valide di fila (ultima: HTTP %s su %s)" % (self.invalide, r.status_code, url[:90])
            )
        return r

    def chiedi(self, metodo, percorso, corpo=None, usa_cache=True):
        url = percorso if percorso.startswith("http") else BASE + percorso
        chiave = hashlib.sha256((metodo + url + json.dumps(corpo, sort_keys=True)).encode()).hexdigest()
        p = os.path.join(self.cache, chiave + ".json")
        if usa_cache and os.path.exists(p):
            d = json.load(open(p, encoding="utf-8"))
            return d["status"], d["testo"]
        r = self._richiesta(metodo, url, corpo)
        testo = r.text
        if usa_cache and r.status_code < 400 and self._valida(r, testo[:4000]):
            json.dump(
                {
                    "status": r.status_code,
                    "testo": testo,
                    "url": url,
                    "corpo": corpo,
                    "quando": datetime.now().isoformat(timespec="seconds"),
                },
                open(p, "w", encoding="utf-8"),
            )
        return r.status_code, testo

    def avanzata(self, corpo):
        st, t = self.chiedi("POST", "/api/v1/ricerca/avanzata", corpo)
        return json.loads(t)

    def esporta(self, corpo_ricerca, formato, richiesta, dest_zip, poll=30, max_attesa=6 * 3600, stato_json=None):
        if os.path.exists(dest_zip):
            return dest_zip
        stato = json.load(open(stato_json)) if stato_json and os.path.exists(stato_json) else {}
        if "token" not in stato:
            corpo = {
                "formato": formato,
                "richiestaExport": richiesta,
                "modalita": "C",
                "tipoRicerca": "A",
                "parametriRicerca": dict(corpo_ricerca, limitaAnniVigenza=False),
            }
            r = self._richiesta("POST", BASE + "/api/v1/ricerca-asincrona/nuova-ricerca", corpo)
            if r.status_code not in (200, 202) or not r.text.strip():
                raise ErroreExport(
                    "nuova-ricerca HTTP %s: %s" % (r.status_code, r.text[:300]),
                    "dimensione" if 400 <= r.status_code < 500 else "altro",
                    r.status_code,
                )
            stato = {
                "token": r.text.strip().strip('"'),
                "creato": datetime.now().isoformat(timespec="seconds"),
                "corpo": corpo,
            }
            if stato_json:
                json.dump(stato, open(stato_json, "w"))
        tok = stato["token"]
        if not stato.get("confermato"):
            r = self._richiesta("PUT", BASE + "/api/v1/ricerca-asincrona/conferma-ricerca", {"token": tok})
            if r.status_code not in (200, 202):
                raise ErroreExport(
                    "conferma HTTP %s: %s" % (r.status_code, r.text[:300]),
                    "dimensione" if r.status_code in (400, 413, 422) else "conferma",
                    r.status_code,
                )
            stato["confermato"] = datetime.now().isoformat(timespec="seconds")
            if stato_json:
                json.dump(stato, open(stato_json, "w"))
        t0 = time.monotonic()
        loc = None
        while time.monotonic() - t0 < max_attesa:
            time.sleep(max(poll, 20))
            r = self._richiesta("GET", BASE + "/api/v1/ricerca-asincrona/check-status/" + tok, allow_redirects=False)
            if r.status_code == 303 or r.headers.get("x-ipzs-location"):
                loc = r.headers.get("x-ipzs-location") or r.headers.get("location")
                break
            try:
                s = r.json()
            except Exception:
                s = {}
            stato["ultimo_stato"] = s
            if s.get("stato") in (4, 5):
                raise ErroreExport("esportazione fallita: %s" % s, "carico" if s.get("stato") == 5 else "errore")
        if not loc:
            raise TimeoutError(
                "esportazione non pronta entro %d s; ultimo stato %s" % (max_attesa, stato.get("ultimo_stato"))
            )
        stato["download"] = "ottenuto"
        r = self._richiesta("GET", loc, stream=True)
        if r.status_code != 200:
            raise RuntimeError("download HTTP %s" % r.status_code)
        part = dest_zip + ".part"
        with open(part, "wb") as f:
            for blocco in r.iter_content(1 << 20):
                f.write(blocco)
        os.replace(part, dest_zip)
        stato["scaricato"] = datetime.now().isoformat(timespec="seconds")
        stato["secondi_totali"] = round(time.monotonic() - t0)
        if stato_json:
            json.dump(stato, open(stato_json, "w"))
        return dest_zip
