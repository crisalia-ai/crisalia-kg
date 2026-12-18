"""Fingerprint of a sample run, compared with the value stored in samples/FINGERPRINT."""

import gzip
import hashlib
import json
import sys
from pathlib import Path

VOLATILI = ("secondi", "task", "nodo", "maxrss")


def pulisci(x, sostituzioni):
    if isinstance(x, dict):
        return {k: pulisci(v, sostituzioni) for k, v in x.items() if not k.startswith(VOLATILI)}
    if isinstance(x, list):
        return [pulisci(v, sostituzioni) for v in x]
    if isinstance(x, str):
        for vecchio, nuovo in sostituzioni:
            x = x.replace(vecchio, nuovo)
        return x
    return x


def canonico(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def impronta(out: Path, radice: Path) -> str:
    lettura = out / "lettura"
    sostituzioni = [(str(lettura), "<D>"), (str(out), "<OUT>"), (str(radice), "<ROOT>")]
    righe = []
    for f in sorted((lettura / "atti").glob("*.json")):
        with gzip.open(lettura / "storico" / (f.stem + ".json.gz"), "rt", encoding="utf-8") as g:
            storico = hashlib.sha256(canonico(pulisci(json.load(g), sostituzioni))).hexdigest()
        atto = hashlib.sha256(canonico(pulisci(json.loads(f.read_text(encoding="utf-8")), sostituzioni))).hexdigest()
        righe.append("%s\t%s\t%s" % (f.stem, storico, atto))
    if not righe:
        raise SystemExit("no acts in %s" % lettura)
    return hashlib.sha256("\n".join(righe).encode("utf-8")).hexdigest()


def main():
    out = Path(sys.argv[1]).resolve()
    atteso = Path(sys.argv[2])
    radice = Path(__file__).resolve().parents[1]
    valore = impronta(out, radice)
    print("fingerprint %s" % valore)
    if not atteso.exists():
        raise SystemExit("%s not found" % atteso)
    if atteso.read_text(encoding="utf-8").split()[0] != valore:
        raise SystemExit("fingerprint differs from %s" % atteso)
    print("same as %s" % atteso)


if __name__ == "__main__":
    main()
