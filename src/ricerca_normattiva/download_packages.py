"""Downloads the multi-version AKN export per type-year cell, resumable through a manifest."""

import argparse
import json
import os
import sys
import time
import zipfile
from datetime import datetime

from .portale import ErroreExport, Fermata, Occupato, Portale, sha256_file

MAX_TENTATIVI = 3


def ora():
    return datetime.now().isoformat(timespec="seconds")


def conta_zip(z):
    atti = {}
    with zipfile.ZipFile(z) as zf:
        bad = zf.testzip()
        for i in zf.infolist():
            if i.is_dir():
                continue
            c = i.filename.split("/")[0] if "/" in i.filename else i.filename
            atti[c] = atti.get(c, 0) + 1
    return {"atti": len(atti), "versioni": sum(atti.values()), "primo_file_corrotto": bad, "nomi_atti": sorted(atti)}


def carica_celle(scala_json):
    d = json.load(open(scala_json, encoding="utf-8"))
    out = []
    for t in sorted(d["celle"]):
        for y in sorted(d["celle"][t], key=lambda x: int(x)):
            out.append((t, y, int(d["celle"][t][y])))
    return out


class Catalogo:
    def __init__(self, out, intervallo=5.0):
        self.out = out
        for s in ("zip", "manifest", "stato", "cache"):
            os.makedirs(os.path.join(out, s), exist_ok=True)
        self.P = Portale(os.path.join(out, "cache"), os.path.join(out, "richieste.tsv"), intervallo=intervallo)
        self.esiti = os.path.join(out, "esiti.tsv")

    def log(self, cella, esito, nota=""):
        with open(self.esiti, "a", encoding="utf-8") as f:
            f.write("%s\t%s\t%s\t%s\n" % (ora(), cella, esito, nota.replace("\n", " ")[:400]))

    def fallimenti(self):
        n = {}
        if os.path.exists(self.esiti):
            for r in open(self.esiti, encoding="utf-8"):
                p = r.rstrip("\n").split("\t")
                if len(p) >= 3 and p[2].startswith("FALLITA"):
                    n[p[1]] = n.get(p[1], 0) + 1
        return n

    def man_path(self, nome):
        return os.path.join(self.out, "manifest", nome + ".json")

    def zip_path(self, tipo, nome):
        d = os.path.join(self.out, "zip", tipo)
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, nome + ".zip")

    def fatta(self, nome, verifica=False):
        p = self.man_path(nome)
        if not os.path.exists(p):
            return False
        m = json.load(open(p, encoding="utf-8"))
        parti = m.get("parti") or [m]
        for x in parti:
            z = x.get("zip")
            if not z or not os.path.exists(z) or os.path.getsize(z) != x.get("bytes_zip"):
                return False
            if verifica and sha256_file(z) != x.get("sha256"):
                return False
        return True

    def conta_avanzata(self, tipo, anno, mese=None):
        corpo = {
            "filtriMap": {"codice_tipo_provvedimento": tipo, "anno_provvedimento": anno},
            "orderType": "vecchio",
            "paginazione": {"paginaCorrente": 1, "numeroElementiPerPagina": 1},
        }
        if mese:
            corpo["meseProvvedimento"] = mese
        return self.P.avanzata(corpo)["numeroAttiTrovati"]

    def esporta_parte(self, tipo, anno, nome, atteso_faccetta, mese=None):
        z = self.zip_path(tipo, nome)
        sj = os.path.join(self.out, "stato", nome + ".json")
        corpo = {"filtriMap": {"codice_tipo_provvedimento": tipo, "anno_provvedimento": anno}}
        if mese:
            corpo["meseProvvedimento"] = mese
        atteso_av = self.conta_avanzata(tipo, anno, mese)
        t0 = ora()
        try:
            self.P.esporta(corpo, "AKN", "M", z, poll=20, max_attesa=4 * 3600, stato_json=sj)
        except Fermata:
            raise
        except (ErroreExport, TimeoutError, RuntimeError):
            if os.path.exists(sj):
                os.replace(sj, sj + ".fallito." + str(int(time.time())))
            part = z + ".part"
            if os.path.exists(part):
                os.remove(part)
            raise
        st = json.load(open(sj)) if os.path.exists(sj) else {}
        c = conta_zip(z)
        man = {
            "cella": nome,
            "tipo": tipo,
            "anno": anno,
            "mese": mese,
            "formato": "AKN",
            "richiesta": "M",
            "zip": z,
            "bytes_zip": os.path.getsize(z),
            "sha256": sha256_file(z),
            "data_export": st.get("creato", t0),
            "scaricato": st.get("scaricato", ora()),
            "secondi_export": st.get("secondi_totali"),
            "token": st.get("token"),
            "atti_nello_zip": c["atti"],
            "versioni_nello_zip": c["versioni"],
            "zip_testzip_primo_corrotto": c["primo_file_corrotto"],
            "atti_previsti_avanzata": atteso_av,
            "atti_previsti_faccetta": atteso_faccetta,
            "atti_uguali_avanzata": c["atti"] == atteso_av,
            "nomi_atti": c["nomi_atti"],
        }
        return man

    def cella(self, tipo, anno, n_faccetta, verifica=False):
        nome = "%s_%s" % (tipo, anno)
        if self.fatta(nome, verifica):
            return "SALTATA"
        try:
            if os.environ.get("RN_FORZA_SPEZZA") == nome:
                raise ErroreExport("prova: spezzatura forzata", "dimensione")
            man = self.esporta_parte(tipo, anno, nome, n_faccetta)
            json.dump(man, open(self.man_path(nome), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            self.log(
                nome,
                "OK",
                "atti %d/%d versioni %d zip %d B"
                % (man["atti_nello_zip"], man["atti_previsti_avanzata"], man["versioni_nello_zip"], man["bytes_zip"]),
            )
            return "OK"
        except ErroreExport as e:
            if e.tipo not in ("carico", "errore", "dimensione"):
                raise
            self.log(nome, "SPEZZA", "%s: %s" % (e.tipo, e))
        parti, motivi = [], []
        for m in range(1, 13):
            pn = "%s_%02d" % (nome, m)
            pm = self.man_path(pn)
            if os.path.exists(pm):
                parti.append(json.load(open(pm, encoding="utf-8")))
                continue
            try:
                n_m = self.conta_avanzata(tipo, anno, m)
            except Fermata:
                raise
            if n_m == 0:
                continue
            pman = self.esporta_parte(tipo, anno, pn, n_m, mese=m)
            json.dump(pman, open(pm, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            parti.append(pman)
            self.log(pn, "OK", "mese; atti %d/%d" % (pman["atti_nello_zip"], pman["atti_previsti_avanzata"]))
        tot = sum(p["atti_nello_zip"] for p in parti)
        m = {
            "cella": nome,
            "tipo": tipo,
            "anno": anno,
            "spezzata_per_mese": True,
            "parti": parti,
            "atti_nello_zip": tot,
            "versioni_nello_zip": sum(p["versioni_nello_zip"] for p in parti),
            "atti_previsti_faccetta": n_faccetta,
            "atti_uguali_faccetta": tot == n_faccetta,
            "atti_previsti_avanzata_somma_mesi": sum(p["atti_previsti_avanzata"] for p in parti),
        }
        json.dump(m, open(self.man_path(nome), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        self.log(nome, "OK_SPEZZATA", "atti %d su %d (faccetta) in %d mesi" % (tot, n_faccetta, len(parti)))
        return "OK"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--scala", default="", help="scala.json di B1; senza, <cartella di --out>/../B1/scala/scala.json")
    ap.add_argument("--celle", default="")
    ap.add_argument("--budget-s", type=int, default=0)
    ap.add_argument("--verifica", action="store_true")
    a = ap.parse_args()
    scala = a.scala or os.path.join(os.path.dirname(os.path.abspath(a.out)), "B1", "scala", "scala.json")
    celle = carica_celle(scala)
    if a.celle:
        want = [c.split(":") for c in a.celle.split(",")]
        d = {(t, y): n for t, y, n in celle}
        celle = [(t, y, d[(t, y)]) for t, y in want]
    try:
        C = Catalogo(a.out)
    except Occupato as e:
        print("OCCUPATO", e)
        return 4
    t0 = time.monotonic()
    fatte = saltate = fallite = 0
    resto = False
    try:
        for t, y, n in celle:
            nome = "%s_%s" % (t, y)
            if C.fallimenti().get(nome, 0) >= MAX_TENTATIVI:
                fallite += 1
                continue
            if a.budget_s and time.monotonic() - t0 > a.budget_s and not C.fatta(nome):
                resto = True
                break
            try:
                r = C.cella(t, y, n, a.verifica)
                saltate += r == "SALTATA"
                fatte += r == "OK"
            except Fermata:
                raise
            except Exception as e:
                C.log(nome, "FALLITA", "%s: %s" % (type(e).__name__, e))
                fallite += 1
    except Fermata as e:
        C.log("-", "FERMATA", str(e))
        print("FERMATA", e)
        return 3
    pend = [
        c
        for c in celle
        if not C.fatta("%s_%s" % (c[0], c[1])) and C.fallimenti().get("%s_%s" % (c[0], c[1]), 0) < MAX_TENTATIVI
    ]
    print(
        "celle %d: scaricate %d, saltate %d, fallite(sessione) %d, da fare %d, richieste %d"
        % (len(celle), fatte, saltate, fallite, len(pend), C.P.n_richieste)
    )
    return 75 if (resto and pend) else 0


if __name__ == "__main__":
    sys.exit(main())
