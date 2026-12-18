#!/bin/bash
set -euo pipefail
umask 0002
: "${OUT:?}"; : "${C:?}"
source "$C/hpc/costruisci/lib.sh"
carica_config
attiva_ambiente
export TMPDIR=${TMPDIR:-$OUT/tmp_${SLURM_JOB_ID}}; mkdir -p "$TMPDIR"
trap 'riga_stato istanza FAILED "job uscito prima della fine (log/istanza_${SLURM_JOB_ID}.out)"' ERR
NEO=$CFG_AMBIENTE_NEO4J; JDK=$CFG_AMBIENTE_JDK; GD=$OUT/grafo
export JAVA_HOME=$JDK; export PATH="$JAVA_HOME/bin:$PATH"; export NEO4J_HOME=$NEO
echo "== java dell'istanza (JAVA_HOME=$JAVA_HOME)"; java -version 2>&1
M=$(java -version 2>&1 | sed -n '1s/.*version "\([0-9]*\).*/\1/p')
[ "$M" = "$CFG_AMBIENTE_JDK_MAGGIORE" ] || { echo "JDK $M, atteso $CFG_AMBIENTE_JDK_MAGGIORE"; exit 5; }
echo "== neo4j-admin"; "$NEO/bin/neo4j-admin" --version 2>&1 | head -1
[ -s $GD/csv/MANIFEST.json ] || { echo "CSV assenti"; exit 2; }
[ -s $OUT/MARCA_ATTI.tsv ] || { echo "MARCA_ATTI.tsv assente"; exit 2; }

prepara_istanza() {
  local R=$1
  rm -rf "$R"; mkdir -p $R/conf $R/data $R/logs $R/run; cp $NEO/conf/* $R/conf/
  P=$((21000 + SLURM_JOB_ID % 20000)); while ss -ltn 2>/dev/null | grep -q ":$P "; do P=$((P+1)); done
  grep -v -E '^(dbms\.usage_report\.enabled|server\.directories\.(data|logs|run)|server\.default_listen_address|server\.bolt\.listen_address|server\.https?\.enabled|server\.memory\.(heap\.(initial|max)_size|pagecache\.size))=' "$NEO/conf/neo4j.conf" > $R/conf/neo4j.conf
  cat >> $R/conf/neo4j.conf <<EOC

dbms.usage_report.enabled=false
server.directories.data=$R/data
server.directories.logs=$R/logs
server.directories.run=$R/run
server.default_listen_address=127.0.0.1
server.bolt.listen_address=127.0.0.1:$P
server.http.enabled=false
server.https.enabled=false
server.memory.heap.initial_size=$CFG_AMBIENTE_NEO4J_HEAP
server.memory.heap.max_size=$CFG_AMBIENTE_NEO4J_HEAP
server.memory.pagecache.size=$CFG_AMBIENTE_NEO4J_PAGECACHE
EOC
  export NEO4J_CONF=$R/conf
  export P
}
nuova_password() {
  NEO4J_PASSWORD=$(python -c "import secrets;print(secrets.token_hex(24))"); export NEO4J_PASSWORD
  "$NEO/bin/neo4j-admin" dbms set-initial-password "$NEO4J_PASSWORD" > /dev/null
}
attendi_bolt() {
  for i in $(seq 1 60); do python -c "
import os
from neo4j import GraphDatabase
d=GraphDatabase.driver('bolt://127.0.0.1:$P',auth=('neo4j',os.environ['NEO4J_PASSWORD']));d.verify_connectivity();d.close()" 2>/dev/null && return 0; sleep 5; done
  return 1
}
export -f attendi_bolt
avvio() { "$NEO/bin/neo4j" start > /dev/null; attendi_bolt; }
ferma() { "$NEO/bin/neo4j" stop > /dev/null; unset NEO4J_PASSWORD; trap - EXIT; }
export NEO
export -f avvio
await_indici() { python -c "
import os
from neo4j import GraphDatabase
d=GraphDatabase.driver('bolt://127.0.0.1:$P',auth=('neo4j',os.environ['NEO4J_PASSWORD']))
with d.session() as s: s.run('CALL db.awaitIndexes(1800)').consume()
d.close()"; }
export -f await_indici
PY="python -m ricerca_normattiva"
sola_misura() { "$@" || { [ "${CFG_FASI_MISURA_SOLTANTO:-0}" = "1" ] && echo "FAILED, IGNORED (measure only): $*" >&2; }; }
OFFHEAP=(); [ -z "${CFG_AMBIENTE_IMPORT_OFFHEAP:-}" ] || OFFHEAP=(--max-off-heap-memory="$CFG_AMBIENTE_IMPORT_OFFHEAP")

prepara_istanza $GD/istanza_a
ARGS=(); for f in $GD/csv/nodi_*.csv; do ARGS+=("--nodes=$f"); done; for f in $GD/csv/archi_*.csv; do ARGS+=("--relationships=$f"); done
misura import "$NEO/bin/neo4j-admin" database import full neo4j "${ARGS[@]}" --id-type=string --array-delimiter="U+001F" --multiline-fields=true --read-buffer-size=64m \
  --overwrite-destination=true --skip-bad-relationships=false --skip-duplicate-nodes=false ${OFFHEAP[@]+"${OFFHEAP[@]}"} --report-file=$GD/import.report --threads="${SLURM_CPUS_PER_TASK:-8}" > $GD/import.log 2>&1 \
  || { tail -40 $GD/import.log; exit 3; }
nuova_password
set +e; misura avvio_a bash -c 'avvio'; RC=$?; set -e
[ $RC -eq 0 ] || exit 6
trap '"$NEO/bin/neo4j" stop > /dev/null 2>&1 || true' EXIT
sola_misura misura verifica_manifest $PY.grafo_esporta verifica --porta $P --manifest $GD/csv/MANIFEST.json --out $GD/verifica.json
misura indici python "$C/hpc/costruisci/indici.py" $P
misura marca_in_grafo python "$C/hpc/costruisci/marca_in_grafo.py" $P $OUT/MARCA_ATTI.tsv $GD/marca.json
cat $GD/marca.json
sola_misura python -c "import json,sys;m=json.load(open('$GD/marca.json'));sys.exit(0 if m['letti_senza_marca']==0 and m['atti_marcati']==m['righe'] else 9)"
misura impronta_a $PY.impronta --porta $P --out $GD/impronta_A.json > /dev/null
pico_processo neo4j_a_picco "$(cat $GD/istanza_a/run/neo4j.pid)"
ferma
mkdir -p $OUT/dump; rm -f $OUT/dump/neo4j.dump $OUT/dump/neo4j.dump.sha256
misura dump "$NEO/bin/neo4j-admin" database dump neo4j --to-path=$OUT/dump --overwrite-destination=true > $OUT/dump/dump.log 2>&1 || { tail -20 $OUT/dump/dump.log; exit 7; }
( cd $OUT/dump && sha256sum neo4j.dump > neo4j.dump.sha256 )
du -sb $GD/istanza_a/data/databases/neo4j $GD/csv | tee $GD/disco_a.txt
du -sb $OUT/dump/neo4j.dump | tee -a $GD/disco_a.txt
rm -rf $GD/istanza_a
( cd $OUT/dump && sha256sum -c neo4j.dump.sha256 )
prepara_istanza $GD/istanza_b
misura load "$NEO/bin/neo4j-admin" database load neo4j --from-path=$OUT/dump --overwrite-destination=true > $GD/load_b.log 2>&1 || { tail -20 $GD/load_b.log; exit 3; }
nuova_password
set +e; misura avvio_b bash -c 'avvio; await_indici'; RC=$?; set -e
[ $RC -eq 0 ] || exit 6
trap '"$NEO/bin/neo4j" stop > /dev/null 2>&1 || true' EXIT
misura impronta_b $PY.impronta --porta $P --out $GD/impronta_B.json > /dev/null
if [ "$CFG_FASI_CONTROLLI_K" = "1" ]; then
  sola_misura misura controlli_k bash "$C/hpc/costruisci/controlli_k.sh"
fi
misura conteggi python "$C/hpc/costruisci/conteggi.py" $P $GD/conteggi.json
pico_processo neo4j_b_picco "$(cat $GD/istanza_b/run/neo4j.pid)"
ferma
rm -rf $GD/istanza_b
trap - ERR
U=$(python -c "
import json
a=json.load(open('$GD/impronta_A.json')); b=json.load(open('$GD/impronta_B.json')); v=json.load(open('$GD/verifica.json'))
k=('nodi','archi','somma_nodi','somma_archi','impronta')
u=all(a[x]==b[x] for x in k) and v['ok']
json.dump({'impronta_uguale':all(a[x]==b[x] for x in k),'verifica_manifest':v['ok'],'A':{x:a[x] for x in k},'B':{x:b[x] for x in k}},open('$GD/ESITO_IMPRONTE.json','w'),indent=1)
print('PASSED' if u else 'FAILED')")
riga_stato istanza "$U" "verifica contro il manifest, marca, impronta A, dump (dump/neo4j.dump.sha256), impronta B = A: $U (grafo/ESITO_IMPRONTE.json)"
