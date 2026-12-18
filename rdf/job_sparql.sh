#!/bin/bash
#SBATCH -J rdf_sparql
#SBATCH -c 2
#SBATCH --mem=16000M
#SBATCH -t 02:00:00
set -euo pipefail
OUT=$1; RQ=$2
R=${RDF_CODE_DIR:-$PWD}
E=${RDF_PYTHON:-python3}
export TMPDIR=$OUT/tmp_$SLURM_JOB_ID; mkdir -p $TMPDIR $OUT/sparql
echo "inizio $(date -Is)"
$E $R/sparql_sottoinsieme.py $OUT/parti $R/rdf.yaml $RQ $OUT/sparql
rmdir $TMPDIR 2>/dev/null || true; echo "fine $(date -Is)"
