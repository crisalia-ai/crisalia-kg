"""Streams the CSV files of the graph to N-Triples with ELI and OWL-Time terms, one CSV file per process."""

import csv
import json
import re
import sys
from urllib.parse import quote

import yaml

csv.field_size_limit(2**31 - 1)
cfg = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
csvdir, nome, outp = sys.argv[2], sys.argv[3], sys.argv[4]
D, V = cfg["namespace"]["dati"], cfg["namespace"]["vocabolario"]
SEP = cfg["separatore_liste"]
ELI, TIME = cfg["ontologie"]["eli"]["iri"], cfg["ontologie"]["time"]["iri"]
RDF_TYPE = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
XSD = "http://www.w3.org/2001/XMLSchema#"
SAFE = "/-_.~!$&'()*+,;=:@"


def iri(i):
    return "<" + D + quote(i, safe=SAFE) + ">"


def e(t):
    return "<" + ELI + t + ">"


def t_(t):
    return "<" + TIME + t + ">"


def v(t):
    return "<" + V + t + ">"


ESC = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t"}
RX_ESC = re.compile(r'[\\"\n\r\t]')


def lit(s, dt=None):
    s = RX_ESC.sub(lambda m: ESC[m.group(0)], s)
    return '"' + s + '"' + ("^^<" + XSD + dt + ">" if dt else "")


RX_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DT = {"date": "date", "boolean": "boolean", "long": "integer", "int": "integer"}
STATO_ELI = {"vigente": "InForce-inForce", "abrogato": "InForce-notInForce"}
NODO = {
    "Atto": [e("LegalResource")],
    "Partizione": [e("LegalResourceSubdivision")],
    "Allegato": [e("LegalResource")],
    "Intervallo": [e("LegalExpression"), t_("Interval")],
    "Evento": [],
    "Ambiguo": [],
}
DIRETTI = {
    "CONTIENE": e("has_part"),
    "HA_INTERVALLO": e("is_realized_by"),
    "SEGUE": t_("before"),
    "HA_ALLEGATO": e("has_annex"),
    "EVENTO": v("evento"),
    "CAUSATO_DA": v("causato_da"),
}
REIFICATI = {
    "NOVELLA": ("Novella", e("amends")),
    "MODIFICA": ("Modifica", e("amends")),
    "ABROGATO_DA": ("Abrogazione", e("repealed_by")),
    "CITA": ("Citazione", e("cites")),
    "CITA_AMBIGUA": ("CitazioneAmbigua", v("cita_ambigua")),
}
cont = {"righe": 0, "triple": 0, "per_predicato": {}, "per_classe_v": {}, "date_non_valide": 0}
out = sys.stdout if outp == "-" else open(outp, "w", encoding="utf-8", newline="\n")
buf = []


def w(s, p, o):
    buf.append(f"{s} {p} {o} .\n")
    cont["per_predicato"][p] = cont["per_predicato"].get(p, 0) + 1


def flush():
    out.write("".join(buf))
    cont["triple"] += len(buf)
    buf.clear()


def valori(col, val):
    nm, _, ty = col.partition(":")
    if ty.endswith("[]"):
        base = DT.get(ty[:-2])
        return nm, [lit(x, base) for x in val.split(SEP) if x != ""]
    dt = DT.get(ty)
    if dt == "date" and not RX_DATA.match(val):
        cont["date_non_valide"] += 1
        return nm, [lit(val)]
    if dt == "boolean":
        val = val.lower()
    return nm, [lit(val, dt)]


with open(f"{csvdir}/{nome}", encoding="utf-8", newline="") as f:
    rd = csv.reader(f)
    head = next(rd)
    nodi = head[0] == "id:ID"
    for n, row in enumerate(rd, 1):
        cont["righe"] += 1
        r = dict(zip(head, row))
        if nodi:
            lab, i = r[":LABEL"], r["id:ID"]
            s = iri(i)
            w(s, RDF_TYPE, v(lab))
            cont["per_classe_v"][lab] = cont["per_classe_v"].get(lab, 0) + 1
            for c in NODO[lab]:
                w(s, RDF_TYPE, c)
            w(s, v("id"), lit(i))
            if lab in ("Atto", "Partizione"):
                w(s, e("id_local"), lit(i))
            if lab == "Atto":
                if r.get("stato_vigenza") in STATO_ELI:
                    w(s, e("in_force"), e(STATO_ELI[r["stato_vigenza"]]))
                if RX_DATA.match(r.get("data_abrogazione") or ""):
                    w(s, e("date_no_longer_in_force"), lit(r["data_abrogazione"], "date"))
            if lab in ("Partizione", "Allegato") and r.get("atto"):
                w(s, v("di_atto"), iri(r["atto"]))
            if lab == "Intervallo":
                if r.get("partizione"):
                    w(s, e("realizes"), iri(r["partizione"]))
                for k, pr in (("dal:date", "hasBeginning"), ("al:date", "hasEnd")):
                    if r.get(k):
                        ist = "<" + s[1:-1] + "/" + k.split(":")[0] + ">"
                        w(s, t_(pr), ist)
                        w(ist, RDF_TYPE, t_("Instant"))
                        w(ist, t_("inXSDDate"), lit(r[k], "date"))
            for col in head[2:]:
                if r[col] == "":
                    continue
                nm, ls = valori(col, r[col])
                for x in ls:
                    w(s, v(nm), x)
        else:
            ty, a, b = r[":TYPE"], iri(r[":START_ID"]), iri(r[":END_ID"])
            if ty in DIRETTI:
                w(a, DIRETTI[ty], b)
            else:
                cl, p = REIFICATI[ty]
                ar = "<" + D + "_arco/" + nome.rsplit(".", 1)[0] + "/" + str(n) + ">"
                w(ar, RDF_TYPE, v(cl))
                cont["per_classe_v"][cl] = cont["per_classe_v"].get(cl, 0) + 1
                w(ar, v("tipo_arco"), lit(ty))
                w(ar, v("sorgente"), a)
                w(ar, v("destinazione"), b)
                w(a, p, b)
                for col in head[3:]:
                    if r[col] == "":
                        continue
                    nm, ls = valori(col, r[col])
                    for x in ls:
                        w(ar, v(nm), x)
        if len(buf) > 200000:
            flush()
flush()
if out is not sys.stdout:
    out.close()
json.dump(cont, sys.stderr, indent=1)
