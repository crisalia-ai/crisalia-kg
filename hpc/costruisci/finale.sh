#!/bin/bash
set -euo pipefail
: "${OUT:?}"; : "${C:?}"
( cd "$OUT" && for d in lettura unione grafo/csv dump codice cypher controlli; do [ -e "$d" ] && printf '%s\t%s\n' "$d" "$(du -sbL "$d" | cut -f1)"; done; true ) > "$OUT/SPAZIO_byte.tsv"
python "$C/hpc/costruisci/esito.py" "$OUT"
