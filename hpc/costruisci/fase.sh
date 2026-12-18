#!/bin/bash
set -euo pipefail
umask 0002
: "${OUT:?}"; : "${C:?}"
FASE=${1:?serve il nome della fase}
source "$C/hpc/costruisci/lib.sh"
carica_config
attiva_ambiente
cd "$OUT"
L=$OUT/lettura
export TMPDIR=${TMPDIR:-$OUT/tmp_${SLURM_JOB_ID:-0}}; mkdir -p "$TMPDIR"
PY="python -m ricerca_normattiva"
risolvi() { case $1 in /*) echo "$1" ;; *) echo "$C/$1" ;; esac; }
[ -z "${CFG_INGRESSI_TEMPO_CONFIG:-}" ] || export KG_TEMPO_CONFIG=$(risolvi "$CFG_INGRESSI_TEMPO_CONFIG")
[ -z "${CFG_INGRESSI_ALLEGATI_CONFIG:-}" ] || export KG_ALLEGATI_CONFIG=$(risolvi "$CFG_INGRESSI_ALLEGATI_CONFIG")
KD=""; [ -z "${CFG_INGRESSI_K_DICHIARATI:-}" ] || KD="--k-dichiarati '$(risolvi "$CFG_INGRESSI_K_DICHIARATI")'"
case $FASE in
ambiente)
  A=$OUT/log/ambiente.txt
  {
    echo "# ambiente della costruzione $(date -Is) nodo $(hostname -s)"
    echo "## sistema"; uname -a; grep -m1 'model name' /proc/cpuinfo || true; nproc; grep MemTotal /proc/meminfo
    echo "## python"; python --version 2>&1; which python
    echo "## pip freeze"; python -m pip freeze 2>&1
    echo "## java (quello delle istanze Neo4j: $CFG_AMBIENTE_JDK, atteso $CFG_AMBIENTE_JDK_MAGGIORE)"
    "$CFG_AMBIENTE_JDK/bin/java" -version 2>&1
    echo "## java del login (NON usato)"; (java -version 2>&1 | head -1) || true
    echo "## neo4j"; JAVA_HOME=$CFG_AMBIENTE_JDK PATH="$CFG_AMBIENTE_JDK/bin:$PATH" "$CFG_AMBIENTE_NEO4J/bin/neo4j-admin" --version 2>&1 | head -2
    echo "## slurm"; sbatch --version
  } > "$A" 2>&1
  M=$("$CFG_AMBIENTE_JDK/bin/java" -version 2>&1 | sed -n '1s/.*version "\([0-9]*\).*/\1/p')
  [ "$M" = "$CFG_AMBIENTE_JDK_MAGGIORE" ] || { echo "JDK $M, atteso $CFG_AMBIENTE_JDK_MAGGIORE" | tee -a "$A"; exit 5; }
  ;;
scarica)
  misura scarica $PY.download_packages --out "$CFG_INGRESSI_ZIP_CARTELLA" --budget-s 200000
  ;;
catalogo)
  mkdir -p "$OUT/catalogo"
  misura catalogo $PY.frame --catalogo "$CFG_INGRESSI_ZIP_CARTELLA" --out "$OUT/catalogo/frame.tsv"
  ;;
base)
  [ -s "$L/base/parser_base.yaml" ] || misura base $PY.reading base --wt "$C" --dir "$L" --frame "$CFG_INGRESSI_FRAME"
  ;;
sm)
  misura sm $PY.reading task --campione "$OUT/campione_SM.tsv" --dir "$L" --task "$SLURM_ARRAY_TASK_ID" --n "$NSM" \
    --limite "$CFG_RISORSE_LIMITE_ATTO_S" --storico
  ;;
gp)
  misura gp $PY.grandi prepara --campione "$OUT/campione_G.tsv" --dir "$L" --indice "$SLURM_ARRAY_TASK_ID"
  ;;
gw)
  misura gw $PY.grandi lavora --campione "$OUT/campione_G.tsv" --dir "$L" --etichetta w1 --fino "$CFG_RISORSE_FINO_GW"
  ;;
gr)
  misura gr $PY.grandi riunisci --campione "$OUT/campione_G.tsv" --dir "$L"
  ;;
unione)
  misura unione_controllo python "$C/hpc/costruisci/controlla_grandi.py" "$L" "$OUT/campione_G.tsv"
  misura unione $PY.manifest_lettura --nuova "$L" --campione "$CAMP" --out "$OUT/unione" --etichetta "$(cat "$OUT/COMMIT.txt")"
  ;;
esporta)
  rm -rf "$OUT/grafo"; mkdir -p "$OUT/grafo"
  misura esporta bash -c "set -o pipefail; $PY.grafo_esporta esporta --storici '$OUT/unione/storico' --out '$OUT/grafo/csv' --campione '$CFG_INGRESSI_CATALOGO' $KD | tee '$OUT/grafo/esporta.log'"
  misura conta_allegati $PY.conta_allegati_intestazione --storici "$OUT/unione/storico" --out "$OUT/grafo/CONTA_ALLEGATI_SOLO_INTESTAZIONE.json"
  ;;
correggi)
  [ -d "$OUT/grafo/csv_esporta" ] || mv "$OUT/grafo/csv" "$OUT/grafo/csv_esporta"
  rm -rf "$OUT/grafo/csv"
  misura correggi $PY.correggi --csv "$OUT/grafo/csv_esporta" --out "$OUT/grafo/csv" --config "$OUT/costruzione.yaml" \
    --codice "$C" --commit "$(cat "$OUT/COMMIT.txt")" --catalogo "$CFG_INGRESSI_CATALOGO" | tee "$OUT/grafo/correggi.log"
  ;;
marca)
  misura marca $PY.marca_atti --unione "$OUT/unione" --disambiguati "$OUT/grafo/DISAMBIGUATI.tsv" --out "$OUT/MARCA_ATTI.tsv"
  ;;
cypher)
  misura cypher $PY.export_cypher --csv "$OUT/grafo/csv" --out "$OUT/cypher"
  ;;
finale)
  RCF=0; misura finale bash "$C/hpc/costruisci/finale.sh" || RCF=$?
  python "$C/hpc/costruisci/riepilogo_tempi.py" "$OUT"
  bash "$C/hpc/costruisci/sums.sh" "$OUT" || RCF=1
  riga_stato finale "$([ $RCF -eq 0 ] && echo PASSED || echo FAILED)" "esito della riproduzione (ESITO_RIPRODUZIONE.json), tempi (log/tempi.tsv), SHA256SUMS"
  exit $RCF
  ;;
*) echo "fase sconosciuta: $FASE"; exit 2 ;;
esac
