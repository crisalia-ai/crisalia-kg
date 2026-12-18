"""Reads a two-level YAML build configuration and prints export lines for the shell."""

import shlex
import sys

USO = """Read a two-level YAML build configuration (scalars only) and print `export CFG_SECTION_KEY='value'` lines.
Standard library only, so it runs with the system Python before the environment is activated. Exit 2 on any
line it does not understand: there is no silent fallback.

Usage:
  eval "$(python3 leggi_config.py costruzione.yaml)"
  python3 leggi_config.py costruzione.yaml --sostituisci section.key=value ...   (command-line overrides)
"""


def leggi(testo):
    cfg, sez = {}, None
    for n, riga in enumerate(testo.splitlines(), 1):
        s = riga.split(" #")[0].rstrip() if not riga.lstrip().startswith("#") else ""
        if not s.strip():
            continue
        rientro = len(s) - len(s.lstrip())
        if ":" not in s:
            raise ValueError("riga %d non capita: %r" % (n, riga))
        k, _, v = s.strip().partition(":")
        v = v.strip()
        if rientro == 0:
            if v:
                raise ValueError("riga %d: una sezione non ha valore: %r" % (n, riga))
            sez = k
            cfg[sez] = {}
        else:
            if sez is None:
                raise ValueError("riga %d: chiave fuori da una sezione: %r" % (n, riga))
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            cfg[sez][k] = v
    return cfg


def main(argv):
    if not argv:
        sys.stderr.write(USO)
        return 2
    cfg = leggi(open(argv[0], encoding="utf-8").read())
    if len(argv) > 1:
        if argv[1] != "--sostituisci":
            sys.stderr.write("argomento sconosciuto: %s\n" % argv[1])
            return 2
        for x in argv[2:]:
            kk, _, v = x.partition("=")
            sez, _, k = kk.partition(".")
            if sez not in cfg or k not in cfg[sez]:
                sys.stderr.write("chiave inesistente: %s\n" % kk)
                return 2
            cfg[sez][k] = v
    for sez in cfg:
        for k, v in cfg[sez].items():
            print("export CFG_%s_%s=%s" % (sez.upper(), k.upper(), shlex.quote(v)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
