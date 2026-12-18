#!/bin/bash
set -uo pipefail
: "${OUT:?}"; : "${C:?}"; : "${P:?}"; : "${NEO4J_PASSWORD:?}"
D=$OUT/controlli
mkdir -p "$D"
RC=0
KC=0
V31=""; [ "${CFG_FASI_CORREGGI:-0}" = "1" ] && for r in 0 1 2 3 4 5 6; do v=CFG_REGOLE_R$r; [ "${!v:-0}" = "1" ] && V31="$V31${V31:+,}r$r"; done
python -m ricerca_normattiva.checks controlli --porta "$P" --grafo "$OUT/grafo" --out "$D/CONTROLLI.json" ${V31:+--regole "$V31"} || KC=1
if [ $KC -ne 0 ]; then
  if [ -n "${CFG_CONTROLLI_K_CAMPIONE:-}" ] && [ -s "$D/CONTROLLI.json" ]; then
    python "$C/hpc/costruisci/k_campione.py" "$CFG_CONTROLLI_K_CAMPIONE" --decidi "$D/CONTROLLI.json" || RC=1
  else
    RC=1
  fi
fi
SAM=""; [ "${CFG_FASI_CORREGGI:-0}" = "1" ] && [ "${CFG_REGOLE_R2:-0}" = "1" ] && SAM="--senza-auto-modifiche"
python -m ricerca_normattiva.checks classi $SAM --v1 "$CFG_INGRESSI_V1_CSV" --v2 "$OUT/grafo/csv" --out "$D/CLASSI_v1_v2.json" || RC=1
(cd "$D" && sha256sum CONTROLLI.json CLASSI_v1_v2.json > SHA256SUMS)
E=$([ $RC -eq 0 ] && echo PASSED || echo FAILED)
printf '%s\t%s\t%s\t%s\t%s\n' controlli "${SLURM_JOB_ID:-}" "$E" "$(date -Is)" "30 controlli e confronto per classi con la v1 (controlli/CONTROLLI.json, controlli/CLASSI_v1_v2.json)" >> "$OUT/STATO.tsv"
exit $RC
