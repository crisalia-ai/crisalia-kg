#!/bin/bash
TEMPI_DIR=${TEMPI_DIR:-$OUT/log/tempi}
mkdir -p "$TEMPI_DIR"
misura() {
  local nome=$1; shift
  local f="$TEMPI_DIR/${nome}__${SLURM_JOB_ID:-0}_${SLURM_ARRAY_TASK_ID:-0}.tsv"
  local tf; tf=$(mktemp "$TEMPI_DIR/.t.XXXXXX")
  local i0 i1 ii if_ rc el us sy mx
  i0=$(date +%s.%N); ii=$(date -Is)
  local ee=0; case $- in *e*) ee=1 ;; esac
  set +e
  /usr/bin/time -f "%e %U %S %M" -o "$tf" "$@"
  rc=$?
  [ $ee -eq 1 ] && set -e
  i1=$(date +%s.%N); if_=$(date -Is)
  read -r el us sy mx < <(tail -n 1 "$tf")
  rm -f "$tf"
  awk -v n="$nome" -v j="${SLURM_JOB_ID:-0}" -v t="${SLURM_ARRAY_TASK_ID:-0}" -v h="$(hostname -s)" -v a="$ii" -v b="$if_" \
      -v s="$(awk -v x="$i0" -v y="$i1" 'BEGIN{printf "%.1f", y-x}')" -v u="${us:-0}" -v y="${sy:-0}" -v m="${mx:-0}" -v r="$rc" \
      'BEGIN{c=u+y; printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%.1f\t%.3f\t%.0f\t%s\n", n, j, t, h, a, b, s, c, c/3600, m/1024, r}' >> "$f"
  return $rc
}
pico_processo() {
  local nome=$1 pid=$2
  local f="$TEMPI_DIR/${nome}__${SLURM_JOB_ID:-0}_${SLURM_ARRAY_TASK_ID:-0}.tsv"
  [ -r /proc/$pid/status ] || return 0
  local hwm up cl
  hwm=$(awk '/^VmHWM:/{print $2}' /proc/$pid/status); cl=$(getconf CLK_TCK)
  up=$(awk -v c="$cl" '{printf "%.1f", ($14+$15)/c}' /proc/$pid/stat)
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%.3f\t%.0f\t%s\n' "$nome" "${SLURM_JOB_ID:-0}" "${SLURM_ARRAY_TASK_ID:-0}" "$(hostname -s)" "$(date -Is)" "$(date -Is)" "-" "$up" "$(awk -v x=$up 'BEGIN{print x/3600}')" "$((hwm / 1024))" "0" >> "$f"
}
riga_stato() {
  printf '%s\t%s\t%s\t%s\t%s\n' "$1" "${SLURM_JOB_ID:-0}" "$2" "$(date -Is)" "$3" >> "$OUT/STATO.tsv"
}
carica_config() {
  local S=()
  [ -s "$OUT/sostituzioni.txt" ] && S=(--sostituisci $(cat "$OUT/sostituzioni.txt"))
  eval "$(python3 "$C/hpc/costruisci/leggi_config.py" "$OUT/costruzione.yaml" ${S[@]+"${S[@]}"})"
}
attiva_ambiente() {
  source "$CFG_AMBIENTE_ATTIVA" >/dev/null 2>&1
  export PYTHONPATH=$C/src PYTHONDONTWRITEBYTECODE=1
}
