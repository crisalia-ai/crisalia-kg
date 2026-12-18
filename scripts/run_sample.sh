#!/bin/bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-$ROOT/build/sample}
PY=${PYTHON:-python3}
export PYTHONPATH=$ROOT/src
export PYTHONDONTWRITEBYTECODE=1
rm -rf "$OUT"
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
sed "s|@SAMPLES@|$ROOT/samples|" "$ROOT/samples/catalogue.tsv" > "$OUT/catalogue.tsv"
sed "s|@SAMPLES@|$ROOT/samples|" "$ROOT/samples/frame.tsv" > "$OUT/frame.tsv"
L=$OUT/lettura
$PY -m ricerca_normattiva.reading base --wt "$ROOT" --dir "$L" --frame "$OUT/frame.tsv" > "$OUT/base.log"
$PY -m ricerca_normattiva.reading task --campione "$OUT/catalogue.tsv" --dir "$L" --task 0 --n 1 --storico > "$OUT/reading.log"
$PY -m ricerca_normattiva.manifest_lettura --nuova "$L" --campione "$OUT/catalogue.tsv" --out "$OUT/unione" \
  --etichetta sample > "$OUT/unione.json"
mkdir -p "$OUT/grafo"
$PY -m ricerca_normattiva.grafo_esporta esporta --storici "$OUT/unione/storico" --out "$OUT/grafo/csv_esporta" \
  --campione "$OUT/catalogue.tsv" --k-dichiarati "$ROOT/configs/declared_unreadable_acts.tsv" > "$OUT/grafo/esporta.log"
$PY -m ricerca_normattiva.correggi --csv "$OUT/grafo/csv_esporta" --out "$OUT/grafo/csv" \
  --config "$ROOT/configs/build.yaml" --codice "$ROOT" --commit sample --catalogo "$OUT/catalogue.tsv" \
  > "$OUT/grafo/correggi.log"
$PY -m ricerca_normattiva.export_cypher --csv "$OUT/grafo/csv" --out "$OUT/cypher" > "$OUT/cypher.log"
$PY - "$OUT/grafo/csv/MANIFEST.json" <<'PYEOF'
import json
import sys

m = json.load(open(sys.argv[1], encoding="utf-8"))
for k in ("Atto", "Partizione", "Intervallo", "Evento", "CONTIENE", "HA_INTERVALLO", "EVENTO"):
    print("%-14s %s" % (k, m["conteggi"].get(k, 0)))
PYEOF
echo "sample graph: $OUT/grafo/csv"
