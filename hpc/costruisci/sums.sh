#!/bin/bash
set -euo pipefail
cd "${1:?serve OUT}"
{
  sed 's# neo4j.dump# dump/neo4j.dump#' dump/neo4j.dump.sha256
  sha256sum grafo/csv/MANIFEST.json grafo/impronta_A.json grafo/impronta_B.json grafo/ESITO_IMPRONTE.json grafo/conteggi.json grafo/verifica.json \
    COMMIT.txt MANIFEST_codice.sha256 costruzione.yaml ESITO_RIPRODUZIONE.json log/ambiente.txt log/tempi.tsv log/tempi_riepilogo.tsv
  for x in grafo/K_ATTI.tsv grafo/ANNESSI_DATE.tsv; do [ ! -e "$x" ] || sha256sum "$x"; done
  [ ! -d controlli ] || sha256sum controlli/CONTROLLI.json controlli/CLASSI_v1_v2.json
  if [ -d cypher ]; then
    N=$(ls cypher | wc -l); [ "$N" -gt 0 ] || { echo "cartella cypher vuota" >&2; exit 1; }
    sha256sum cypher/*
  fi
} > SHA256SUMS.tmp
mv SHA256SUMS.tmp SHA256SUMS
