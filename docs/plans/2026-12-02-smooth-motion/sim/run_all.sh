#!/usr/bin/env bash
# Runs the full comparison for the four servo-model variants in parallel. Usage: run_all.sh <python> <so100 parquet> <act npz>
set -euo pipefail
PY=$1; SO=$2; ACT=$3
cd "$(dirname "$0")"
for cfg in "nominal vc" "so100 vc" "stiff vc" "nominal none" "weak vc"; do
  set -- $cfg
  "$PY" -I run_compare.py "$SO" "$ACT" "out/compare_$1_$2.json" --servo "$1" --planner "$2" > "out/compare_$1_$2.log" 2>&1 &
done
wait
