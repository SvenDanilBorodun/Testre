#!/usr/bin/env bash
# VERIFY-B probe P50 (2026-12-02, not product code): host vs ESP32-under-QEMU hashes of the motion arithmetic.
# Usage: verify-b/motion_qemu/run.sh <scratch-dir>   (needs cc and the local image espressif/idf:v5.5.6)
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; OUT="${1:?scratch dir}"; mkdir -p "$OUT"
cc -std=c11 -O1 -Wall -Wextra -fsanitize=address,undefined -o "$OUT/mq_host" "$SRC/main/motion_vectors.c" "$SRC/main/bp_track2.c"
"$OUT/mq_host"
docker run --rm -v "$SRC":/src:ro -v "$OUT":/out espressif/idf:v5.5.6 bash -lc \
  'cp -r /src /work && cd /work && idf.py set-target esp32 >/out/build.log 2>&1 && idf.py build >>/out/build.log 2>&1;
   cd build && esptool.py --chip esp32 merge_bin -o /out/flash.bin --fill-flash-size 4MB @flash_args >/out/merge.log 2>&1;
   (timeout 120 qemu-system-xtensa -nographic -machine esp32 -drive file=/out/flash.bin,if=mtd,format=raw >/out/qemu.log 2>&1 || true);
   grep -a VERIFYB /out/qemu.log'
