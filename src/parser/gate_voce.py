"""Blocks a package with internal keys, forbidden strings or status forms outside the rendering."""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from parser.config import carica
from parser.rendi import in_markdown, righe_di_stato
from parser.testo import normalizza_accenti

USO = """Gate on the package to publish: the published files hold only the text of the acts, its structure and
its metadata. The gate blocks:

  - the keys reserved to diagnostics (`_interno`) in any JSON;
  - forbidden strings (warning signs, notes about optical recognition, personal comments, needs_review,
    nota_fonte, ...), pictographic characters, evaluative phrases;
  - accents still written with an apostrophe (same rule as the normalisation: if normalizza_accenti would
    change something, the text was not normalised);
  - status forms ("(abrogato)", "Abrogato dal ...") outside the rendering: in a .md only the status lines
    produced by rendi.py from the JSON next to it pass, and only if the .md equals that rendering; in any
    other file they are forbidden.

All the criteria are in configs/parser.yaml (section `voce`).

    python src/parser/gate_voce.py FOLDER      exit 0 = clean, 1 = blocked, 2 = wrong usage
"""

FORMA_DI_STATO = "forma di stato fuori dalla resa"


@dataclass
class Violazione:
    file: str
    dove: str
    criterio: str
    estratto: str


def _criteri():
    v = carica()["voce"]
    return (
        v["stringhe"],
        [re.compile(r) for r in v["regex"]],
        [f.lower() for f in v["frasi_valutative"]],
        set(v["chiavi_vietate"]),
        bool(v["accenti_residui"]),
        set(v["estensioni"]),
    )


def controlla_testo(testo: str) -> list[tuple[str, str]]:
    stringhe, regex, frasi, _, accenti, _ = _criteri()
    trovati = []
    basso = testo.lower()
    for s in stringhe:
        i = basso.find(s.lower())
        if i >= 0:
            trovati.append(("stringa vietata %r" % s, testo[max(0, i - 30) : i + 50]))
    for r in regex:
        m = r.search(testo)
        if m:
            trovati.append(("carattere vietato %r" % m.group(0), testo[max(0, m.start() - 30) : m.end() + 30]))
    for f in frasi:
        i = basso.find(f)
        if i >= 0:
            trovati.append(("frase valutativa %r" % f, testo[max(0, i - 30) : i + 60]))
    for r in (re.compile(x) for x in carica()["voce"].get("forme_di_stato") or []):
        m = r.search(testo)
        if m:
            trovati.append((FORMA_DI_STATO, testo[max(0, m.start() - 30) : m.end() + 30]))
    if accenti:
        _, n = normalizza_accenti(testo)
        if n:
            m = re.search(r"[A-Za-zÀ-ÿ]+['’](?![A-Za-zÀ-ÿ])", testo)
            trovati.append(("accenti con apostrofo: %d" % n, m.group(0) if m else ""))
    return trovati


def _json(obj, percorso, chiavi_vietate, out, nome):
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = "%s.%s" % (percorso, k)
            if k in chiavi_vietate:
                out.append(Violazione(nome, p, "chiave vietata %r" % k, ""))
            for crit, estr in controlla_testo(str(k)):
                out.append(Violazione(nome, p + " (chiave)", crit, estr))
            _json(v, p, chiavi_vietate, out, nome)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _json(v, "%s[%d]" % (percorso, i), chiavi_vietate, out, nome)
    elif isinstance(obj, str):
        for crit, estr in controlla_testo(obj):
            out.append(Violazione(nome, percorso, crit, estr))


def _stringhe_xlsx(p: Path) -> list[tuple[str, str]]:
    import xml.etree.ElementTree as ET
    import zipfile

    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    out = []
    with zipfile.ZipFile(p) as z:
        for nome in z.namelist():
            if nome == "xl/sharedStrings.xml" or (nome.startswith("xl/worksheets/") and nome.endswith(".xml")):
                radice = ET.fromstring(z.read(nome))
                for i, si in enumerate(radice.iter(ns + "si" if nome.endswith("sharedStrings.xml") else ns + "is")):
                    out.append(("%s#%d" % (nome, i), "".join(t.text or "" for t in si.iter(ns + "t"))))
    return out


def _righe_di_stato_ammesse(md: Path, testo: str) -> set[str]:
    j = md.with_suffix(".json")
    if not j.is_file():
        return set()
    try:
        doc = json.loads(j.read_text(encoding="utf-8"))
        if in_markdown(doc).encode("utf-8") != md.read_bytes():
            return set()
        return righe_di_stato(doc)
    except (json.JSONDecodeError, KeyError, TypeError, ValueError, AttributeError):
        return set()


def scansiona(cartella: Path) -> list[Violazione]:
    _, _, _, chiavi_vietate, _, estensioni = _criteri()
    cartella = Path(cartella)
    file = [cartella] if cartella.is_file() else sorted(p for p in cartella.rglob("*") if p.is_file())
    out = []
    for p in file:
        suff = p.suffix.lower()
        if suff not in estensioni:
            continue
        nome = str(p.relative_to(cartella)) if cartella.is_dir() else p.name
        if suff == ".xlsx":
            for dove, s in _stringhe_xlsx(p):
                for crit, estr in controlla_testo(s):
                    out.append(Violazione(nome, dove, crit, estr))
            continue
        testo = p.read_text(encoding="utf-8", errors="replace")
        if suff == ".json":
            try:
                _json(json.loads(testo), "$", chiavi_vietate, out, nome)
                continue
            except json.JSONDecodeError:
                out.append(Violazione(nome, "-", "JSON non leggibile", ""))
        if suff == ".jsonl":
            for i, riga in enumerate(testo.splitlines(), 1):
                if riga.strip():
                    try:
                        _json(json.loads(riga), "riga %d $" % i, chiavi_vietate, out, nome)
                    except json.JSONDecodeError:
                        out.append(Violazione(nome, "riga %d" % i, "JSON non leggibile", riga[:80]))
            continue
        ammesse = _righe_di_stato_ammesse(p, testo) if suff == ".md" else set()
        for i, riga in enumerate(testo.splitlines(), 1):
            for crit, estr in controlla_testo(riga):
                if crit == FORMA_DI_STATO and riga in ammesse:
                    continue
                out.append(Violazione(nome, "riga %d" % i, crit, estr))
    return out


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 1:
        print(USO)
        return 2
    viol = scansiona(Path(argv[0]))
    for v in viol:
        print("%s\t%s\t%s\t%s" % (v.file, v.dove, v.criterio, v.estratto.replace("\n", " ")[:120]))
    file_bloccati = len({v.file for v in viol})
    print(
        "gate di voce: %s — %d violazioni in %d file" % ("BLOCCATO" if viol else "PULITO", len(viol), file_bloccati),
        file=sys.stderr,
    )
    return 1 if viol else 0


if __name__ == "__main__":
    sys.exit(main())
