#!/usr/bin/env bash
# Revision 2: the comparison under every condition and both planner models, in parallel.
# Usage: run_all2.sh <python> <pickplace parquet> <sorting parquet> <act npz> <outdir (scratch: JSON > 200 KB)>
set -euo pipefail
PY=$1; PICK=$2; SORT=$3; ACT=$4; OUT=$5
cd "$(dirname "$0")"
mkdir -p "$OUT"
for pl in vc none; do
  for cond in base windows noise2 heavy; do
    "$PY" -I run_compare2.py "$PICK" "$ACT" "$OUT/c2_${cond}_${pl}.json" --cond "$cond" --planner "$pl" > "$OUT/c2_${cond}_${pl}.log" 2>&1 &
  done
  "$PY" -I run_compare2.py "$SORT" "$ACT" "$OUT/c2_sorting_${pl}.json" --cond base --planner "$pl" --scenarios normal,far-start > "$OUT/c2_sorting_${pl}.log" 2>&1 &
done
wait
