#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Run a libFuzzer target of the board protocol in a pinned Ubuntu 24.04 container
# (spec B, B01 acceptance 6; local and spike-only, never in CI — owner Q-B1).
#
#   native/firmware/host/fuzz/run_fuzz_container.sh frame 10000000
#
# Builds fuzz_<target>.c with the container's apt clang and -fsanitize=fuzzer,address,undefined
# (UB is not recovered: every report is a finding), seeds it with every frame, COBS encoding,
# IPC body and payload of the shared vectors (host python3, stdlib), runs it for the given number
# of executions and prints one summary line for native/protocol/fuzz/RUNS.md. The corpus, the
# seeds, the binary and the log stay in native/firmware/host/build/fuzz/ (git-ignored).
# Exit status: libFuzzer's.
set -euo pipefail

target="${1:-frame}"
runs="${2:-10000000}"
seed="${3:-1}"
case "$target" in
  frame) ;;
  *) echo "unknown fuzz target: $target (known: frame)" >&2; exit 2 ;;
esac
case "$runs" in
  ''|*[!0-9]*) echo "runs must be a number" >&2; exit 2 ;;
esac

# ubuntu:24.04, the multi-arch index (resolved 2026-12-07).
IMAGE="ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391"

here="$(cd "$(dirname "$0")" && pwd)"
native="$(cd "$here/../../.." && pwd)"
out="$native/firmware/host/build/fuzz"
mkdir -p "$out/corpus-$target"
rm -rf "$out/seeds-$target"
mkdir -p "$out/seeds-$target"

# Seeds: what each of the target's five uses reads (stream bytes, [type][payload],
# [type][seq][payload], an IPC body, one COBS frame), taken from the shared vectors.
python3 -I - "$native/protocol/vectors/codec_v0.json" "$out/seeds-$target" <<'PY'
import json, os, sys
cases = json.load(open(sys.argv[1], encoding="utf-8"))["cases"]
n = 0
for case in cases:
    if case["kind"] == "dfu_resume":
        continue
    blobs = [bytes.fromhex(case[k]) for k in ("frame", "enc", "body") if k in case]
    if "payload" in case and "type" in case:
        payload = bytes.fromhex(case["payload"])
        blobs += [bytes([case["type"]]) + payload, bytes([case["type"], 0, 0]) + payload]
    for blob in blobs:
        with open(os.path.join(sys.argv[2], f"seed-{n:05d}"), "wb") as fh:
            fh.write(blob)
        n += 1
print(f"{n} seeds")
PY

docker run --rm \
  -e RUNS="$runs" -e TARGET="$target" -e SEED="$seed" \
  -v "$native":/native:ro -v "$out":/out -w /out \
  "$IMAGE" bash -euo pipefail -c '
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq >/dev/null
    apt-get install -y -qq clang >/dev/null
    clang --version | head -n 1 > /out/clang-version.txt
    clang -std=c11 -O1 -g -fsanitize=fuzzer,address,undefined -fno-sanitize-recover=undefined \
      -I /native/firmware/core -I /native/firmware/host/generated \
      /native/firmware/core/bp_frame.c /native/firmware/core/generated/bp_msgs.c \
      "/native/firmware/host/fuzz/fuzz_$TARGET.c" -o "/out/fuzz_$TARGET"
    start=$(date +%s)
    status=0
    "/out/fuzz_$TARGET" -runs="$RUNS" -seed="$SEED" -print_final_stats=1 -artifact_prefix=/out/ \
      "/out/corpus-$TARGET" "/out/seeds-$TARGET" > "/out/fuzz_$TARGET.log" 2>&1 || status=$?
    end=$(date +%s)
    corpus=$(find "/out/corpus-$TARGET" -type f | wc -l)
    execs=$(sed -n "s/^stat::number_of_executed_units: *//p" "/out/fuzz_$TARGET.log" | tail -n 1)
    tail -n 25 "/out/fuzz_$TARGET.log"
    seeds=$(find "/out/seeds-$TARGET" -type f | wc -l)
    echo "SUMMARY target=$TARGET execs=${execs:-?} seconds=$((end - start)) corpus_files=$corpus seeds=$seeds" \
      "exit=$status arch=$(uname -m) clang=\"$(cat /out/clang-version.txt)\""
    exit "$status"
  '
