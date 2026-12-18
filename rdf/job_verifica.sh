#!/bin/bash
#SBATCH -J rdf_ver
#SBATCH -c 2
#SBATCH --mem=20000M
#SBATCH -t 04:00:00
set -euo pipefail
OUT=$1; CONTEGGI=$2
R=${RDF_CODE_DIR:-$PWD}
E=${RDF_PYTHON:-python3}
export TMPDIR=$OUT/tmp_$SLURM_JOB_ID; mkdir -p $TMPDIR
echo "inizio $(date -Is)"
$E $R/verifica_rdf.py $OUT/grafo.nt.gz $CONTEGGI $R/rdf.yaml > $OUT/VERIFICA.md
tail -1 $OUT/VERIFICA.md; rmdir $TMPDIR 2>/dev/null || true; echo "fine $(date -Is)"
