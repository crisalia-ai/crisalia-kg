#!/bin/bash
set -euo pipefail
WT=$(cd "$(dirname "$0")/../.." && pwd)
G="env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE git -C $WT"
OUT=""; CONF="$WT/configs/build.yaml"; CAMP=""; SOST=(); UNIONE=""; ALBERO=0; RIPRENDI=0; PROVA=0; DA_ISTANZA=0
while [ $# -gt 0 ]; do
  case $1 in
    --out) OUT=$2; shift 2 ;; --config) CONF=$2; shift 2 ;; --campione) CAMP=$2; shift 2 ;; --set) SOST+=("$2"); shift 2 ;;
    --unione) UNIONE=$2; shift 2 ;; --albero) ALBERO=1; shift ;; --riprendi) RIPRENDI=1; shift ;; --da-istanza) DA_ISTANZA=1; RIPRENDI=1; shift ;; --prova) PROVA=1; shift ;;
    *) echo "argomento sconosciuto: $1"; exit 2 ;;
  esac
done
[ -n "$OUT" ] || { echo "serve --out DIR"; exit 2; }
[ -s "$CONF" ] || { echo "configurazione non trovata: $CONF"; exit 2; }
[ $PROVA -eq 1 ] || case $OUT in /tmp/*) echo "cartella non ammessa: $OUT"; exit 2 ;; esac
eval "$(python3 "$WT/hpc/costruisci/leggi_config.py" "$CONF" ${SOST[@]+--sostituisci "${SOST[@]}"})"
[ -n "$CAMP" ] || CAMP=$CFG_INGRESSI_CATALOGO
if [ $ALBERO -eq 0 ]; then
  [ -z "$($G status --porcelain --untracked-files=no)" ] || { echo "worktree con modifiche: la costruzione parte solo da un commit (o usa --albero per una prova)"; exit 2; }
fi
COMMIT=$($G rev-parse HEAD); ETICHETTA=$COMMIT; [ $ALBERO -eq 1 ] && ETICHETTA="$COMMIT+albero"
if [ -e "$OUT/JOB.txt" ] && [ $RIPRENDI -eq 0 ]; then echo "gia' lanciata: $(cat "$OUT/JOB.txt") (per riprendere: --riprendi)"; exit 2; fi
if [ $RIPRENDI -eq 1 ]; then
  [ "$(cat "$OUT/COMMIT.txt")" = "$ETICHETTA" ] || { echo "ripresa con un codice diverso da $(cat "$OUT/COMMIT.txt")"; exit 2; }
fi
mkdir -p "$OUT/log/tempi" "$OUT/lettura"
C=$OUT/codice
FILES="src tests configs hpc"
if [ $RIPRENDI -eq 0 ]; then
  rm -rf "$C"; mkdir -p "$C"
  if [ $ALBERO -eq 0 ]; then
    $G archive "$COMMIT" $FILES | tar -x -C "$C"
  else
    ( cd "$WT" && { $G ls-files --cached --others --exclude-standard -- $FILES; } | sort -u | tar -c -T - ) | tar -x -C "$C"
    { $G status --short -- $FILES; echo; $G diff HEAD --stat -- $FILES; } > "$OUT/CODICE_DIFF.txt"
  fi
  (cd "$C" && find $FILES -type f | sort | xargs sha256sum > "$OUT/MANIFEST_codice.sha256")
  echo "$ETICHETTA" > "$OUT/COMMIT.txt"
  cp "$CONF" "$OUT/costruzione.yaml"
  printf '%s\n' ${SOST[@]+"${SOST[@]}"} > "$OUT/sostituzioni.txt"
  sha256sum "$CAMP" > "$OUT/CAMPIONE.sha256"; echo "$CAMP" > "$OUT/CAMPIONE.txt"
fi
cmp -s <(cd "$C" && find $FILES -type f | sort | xargs sha256sum) "$OUT/MANIFEST_codice.sha256" \
  || { echo "il codice congelato in $C non e' piu' quello del manifest"; exit 2; }
export OUT C
source "$C/hpc/costruisci/lib.sh"
carica_config
attiva_ambiente
if [ "$CFG_FASI_LETTURA" = "1" ]; then
  (cd "$OUT"; python -m ricerca_normattiva.dividi_campione --campione "$CAMP" --out "$OUT") | tee "$OUT/CLASSI.json"
  NS=$(grep -vc '^#' "$OUT/campione_SM.tsv"); NS=$((NS - 1)); NG=$(grep -vc '^#' "$OUT/campione_G.tsv"); NG=$((NG - 1))
else
  [ -n "$UNIONE" ] || { echo "con fasi.lettura = 0 serve --unione DIR"; exit 2; }
  ln -sfn "$UNIONE" "$OUT/unione"; echo "unione: collegamento a $UNIONE (solo letta)" > "$OUT/UNIONE_DA.txt"; NS=0; NG=0
fi
NSM=$CFG_RISORSE_N_SM; [ $NSM -le $NS ] || NSM=$NS
P="-p $CFG_SLURM_PARTIZIONE${CFG_SLURM_ESCLUDI:+ --exclude=$CFG_SLURM_ESCLUDI}"
EXP="--export=ALL,OUT=$OUT,C=$C,NSM=$NSM,CAMP=$CAMP"
S() { if [ $PROVA -eq 1 ]; then echo "sbatch $*" >&2; echo 0; else sbatch --parsable --kill-on-invalid-dep=yes "$@"; fi; }
F="bash $C/hpc/costruisci/fase.sh"
riga() { printf '%s\t%s\t%s\t%s\n' "$1" "$2" "$(date -Is)" "$3" >> "$OUT/STATO.tsv"; }

if [ $DA_ISTANZA -eq 1 ]; then
  [ -s "$OUT/grafo/csv/MANIFEST.json" ] && [ -s "$OUT/MARCA_ATTI.tsv" ] || { echo "mancano CSV o MARCA_ATTI.tsv: --da-istanza non si puo' usare"; exit 2; }
  JA=-; J0=-; JS=-; JP=-; JW=-; JR=-; JU=-; JD=-; JC=-; JE=-; JM=-; JY=-; JK=-; DEPF=""; DEPM=""; DEPK=""
  if [ "$CFG_FASI_CYPHER" = "1" ]; then
    JY=$(S -J gn_cypher $P -c 1 --mem=$CFG_RISORSE_MEM_CYPHER -t $CFG_RISORSE_T_CYPHER -o "$OUT/log/cypher_%j.out" $EXP --wrap "$F cypher"); DEPF=":$JY"
  fi
else
JA=$(S -J gn_ambiente $P -c 1 --mem=4G -t 00:20:00 -o "$OUT/log/ambiente_%j.out" $EXP --wrap "$F ambiente")
  PREC=":$JA"; J0=-; JS=-; JP=-; JW=-; JR=-; JU=-; JD=-; JC=-
  if [ "$CFG_FASI_SCARICA" = "1" ]; then
    JD=$(S -J gn_scarica $P -c 2 --mem=8G -t 2-12:00:00 --dependency=afterok$PREC -o "$OUT/log/scarica_%j.out" $EXP --wrap "$F scarica"); PREC="$PREC:$JD"
  fi
  if [ "$CFG_FASI_CATALOGO" = "1" ]; then
    JC=$(S -J gn_catalogo $P -c 1 --mem=8G -t 04:00:00 --dependency=afterok$PREC -o "$OUT/log/catalogo_%j.out" $EXP --wrap "$F catalogo"); PREC="$PREC:$JC"
  fi
  DEPU=""
  if [ "$CFG_FASI_LETTURA" = "1" ]; then
    J0=$(S -J gn_base $P -c 1 --mem=4G -t 00:30:00 --dependency=afterok$PREC -o "$OUT/log/base_%j.out" $EXP --wrap "$F base")
    DEP=""
    if [ $NS -gt 0 ]; then
      JS=$(S -J gn_SM --dependency=afterok:$J0 $P -c 1 --mem=$CFG_RISORSE_MEM_SM -t $CFG_RISORSE_T_SM --array=0-$((NSM - 1))${CFG_RISORSE_SM_CONTEMPORANEI:+%$CFG_RISORSE_SM_CONTEMPORANEI} -o "$OUT/log/SM_%A_%a.out" $EXP --wrap "$F sm")
      DEP="$DEP:$JS"
    fi
    if [ $NG -gt 0 ]; then
      JP=$(S -J gn_Gp --dependency=afterok:$J0 $P -c 1 --mem=$CFG_RISORSE_MEM_GP -t $CFG_RISORSE_T_GP --array=0-$((NG - 1))%$CFG_RISORSE_GP_CONTEMPORANEI -o "$OUT/log/Gp_%A_%a.out" $EXP --wrap "$F gp")
      JW=$(S -J gn_Gw --dependency=afterok:$J0 $P -c 1 --mem=$CFG_RISORSE_MEM_GW -t $CFG_RISORSE_T_GW --array=0-$((CFG_RISORSE_N_GW - 1)) -o "$OUT/log/Gw_%A_%a.out" $EXP --wrap "$F gw")
      JR=$(S -J gn_Gr --dependency=afterany:$JW:$JP $P -c 1 --mem=$CFG_RISORSE_MEM_GR -t $CFG_RISORSE_T_GR -o "$OUT/log/Gr_%j.out" $EXP --wrap "$F gr")
      DEP="$DEP:$JR"
    fi
    JU=$(S -J gn_unione $P -c 1 --mem=$CFG_RISORSE_MEM_UNIONE -t $CFG_RISORSE_T_UNIONE --dependency=afterok$DEP -o "$OUT/log/unione_%j.out" $EXP --wrap "$F unione")
    DEPE=":$JU"
  else
    DEPE=":$JA"
  fi
  JE=$(S -J gn_esporta $P -c $CFG_RISORSE_CPU_ESPORTA --mem=$CFG_RISORSE_MEM_ESPORTA -t $CFG_RISORSE_T_ESPORTA --dependency=afterok$DEPE -o "$OUT/log/esporta_%j.out" $EXP --wrap "$F esporta")
  JK=-; DEPK=""
  if [ "${CFG_FASI_CORREGGI:-0}" = "1" ]; then
    JK=$(S -J gn_correggi $P -c 1 --mem=$CFG_RISORSE_MEM_CORREGGI -t $CFG_RISORSE_T_CORREGGI --dependency=afterok:$JE -o "$OUT/log/correggi_%j.out" $EXP --wrap "$F correggi"); DEPK=":$JK"
  fi
  JM=$(S -J gn_marca $P -c 1 --mem=$CFG_RISORSE_MEM_MARCA -t $CFG_RISORSE_T_MARCA --dependency=afterok:$JE -o "$OUT/log/marca_%j.out" $EXP --wrap "$F marca")
  JY=-; DEPF=""
  if [ "$CFG_FASI_CYPHER" = "1" ]; then
    JY=$(S -J gn_cypher $P -c 1 --mem=$CFG_RISORSE_MEM_CYPHER -t $CFG_RISORSE_T_CYPHER --dependency=afterok:$JE$DEPK -o "$OUT/log/cypher_%j.out" $EXP --wrap "$F cypher"); DEPF=":$JY"
  fi
  DEPM=":$JM$DEPK"
fi
JN=$(S -J gn_istanza $P -c $CFG_RISORSE_CPU_ISTANZA --mem=$CFG_RISORSE_MEM_ISTANZA -t $CFG_RISORSE_T_ISTANZA ${DEPM:+--dependency=afterok$DEPM} -o "$OUT/log/istanza_%j.out" $EXP "$C/hpc/costruisci/istanza.sbatch")
JF=$(S -J gn_finale $P -c 1 --mem=8G -t $CFG_RISORSE_T_FINALE --dependency=afterok:$JN$DEPF -o "$OUT/log/finale_%j.out" $EXP --wrap "$F finale")
JKT=""; [ "$JK" = "-" ] || JKT=" correggi $JK"
J="ambiente $JA scarica $JD catalogo $JC base $J0 SM $JS Gp $JP Gw $JW Gr $JR unione $JU esporta $JE${JKT} marca $JM cypher $JY istanza $JN finale $JF"
if [ $PROVA -eq 1 ]; then echo "PROVA (nessun job sottomesso): $J"; exit 0; fi
echo "$J codice $ETICHETTA $(date -Is)" | tee -a "$OUT/JOB.txt"
riga costruzione_lanciata NOTA "$J; codice $ETICHETTA; campione $CAMP ($NS SM, $NG G)"
