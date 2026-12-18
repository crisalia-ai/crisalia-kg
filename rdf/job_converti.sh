#!/bin/bash
#SBATCH -J rdf_conv
#SBATCH -c 12
#SBATCH --mem=24000M
#SBATCH -t 03:00:00
set -euo pipefail
CSV=$1; OUT=$2
R=${RDF_CODE_DIR:-$PWD}
E=${RDF_PYTHON:-python3}
export TMPDIR=$OUT/tmp_$SLURM_JOB_ID; mkdir -p $TMPDIR $OUT/parti
cd $R
sha256sum converti.py rdf.yaml > $OUT/CODICE.sha256
echo "inizio $(date -Is) host $(hostname) csv $CSV"
ls $CSV/*.csv | xargs -n1 basename | sort > $OUT/FILE_CSV.txt
conv() { f=$1; b=${f%.csv}
  $E converti.py rdf.yaml "$CSV" "$f" - 2> "$OUT/parti/$b.conteggi.json" | gzip -6 > "$OUT/parti/$b.nt.gz"
  echo "fatto $f $(date -Is)"; }
export -f conv; export E CSV OUT
cat $OUT/FILE_CSV.txt | xargs -P 12 -I{} bash -c 'conv {}'
for f in $(cat $OUT/FILE_CSV.txt); do b=${f%.csv}; python3 -c "import json,sys;json.load(open(sys.argv[1]))" $OUT/parti/$b.conteggi.json; done
for f in $(cat $OUT/FILE_CSV.txt); do cat $OUT/parti/${f%.csv}.nt.gz; done > $OUT/grafo.nt.gz
gzip -t $OUT/grafo.nt.gz
ls -l $OUT/grafo.nt.gz; sha256sum $OUT/grafo.nt.gz > $OUT/grafo.nt.gz.sha256
rmdir $TMPDIR 2>/dev/null || true
echo "fine $(date -Is)"
