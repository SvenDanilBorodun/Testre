#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# The spike locks of S7 (two: LeRobot 0.5.1, and 0.6.1 for gate B-S7-061) and S16 (spec B, B04):
# CPython 3.13, Windows x86-64, hashed, binary wheels only, compiled with the ONE uv the repository
# pins (.github/scripts/uv-requirements.txt, installed from .github/scripts/uv-requirements.lock with
# --require-hashes). Spike-only: the product locks are spec C's C4-01.
#
#   native/spikes/windows/stack/compile_lock.sh write   regenerate after an input changed
#   native/spikes/windows/stack/compile_lock.sh check   fail when a lock differs from its input
#
# uv keeps the versions an existing output already pins, so `write` moves only what an input moved
# (delete a lock to re-resolve it from scratch). Runs on any host: the platform and the interpreter
# are uv's flags, nothing is installed.
set -euo pipefail

mode="${1:-}"
case "$mode" in
  write|check) ;;
  *) echo "usage: $0 write|check" >&2; exit 2 ;;
esac

cd "$(git rev-parse --show-toplevel)"

UV="${UV:-uv}"
want="$(sed -n 's/^uv==\([0-9.]*\)$/\1/p' .github/scripts/uv-requirements.txt)"
have="$("$UV" --version | awk '{print $2}')"
if [ -z "$want" ] || [ "$have" != "$want" ]; then
  echo "compile_lock.sh: uv ${want:-?} required (.github/scripts/uv-requirements.txt), found ${have:-none}" >&2
  exit 1
fi

here=native/spikes/windows/stack
failed=0

# lock OUTPUT INPUT EXTRA_FLAGS
lock() {
  local out="$1" input="$2" extra="$3"
  local target="$out"
  if [ "$mode" = check ]; then
    target="$(mktemp)"
    if [ -f "$out" ]; then cp "$out" "$target"; fi
  fi
  # shellcheck disable=SC2086  # $extra is a list of flags (possibly empty)
  "$UV" pip compile "$input" --quiet --generate-hashes --only-binary :all: \
    --python-version 3.13 --python-platform x86_64-pc-windows-msvc $extra \
    --custom-compile-command "$here/compile_lock.sh write" \
    -o "$target"
  if [ "$mode" = check ]; then
    if ! diff -u "$out" "$target"; then
      echo "compile_lock.sh: $out does not match $input; run $here/compile_lock.sh write" >&2
      failed=1
    fi
    rm -f "$target"
  else
    echo "wrote $out"
  fi
}

lock "$here/spike-lock-cp313-win.txt" "$here/spike-requirements-cp313-win.in" \
  "--no-emit-package rerun-sdk --no-emit-package wandb --no-emit-package cmake --no-emit-package imageio-ffmpeg --no-emit-package pynput"

lock "$here/capture-lock-cp313-win.txt" "$here/capture-requirements-cp313-win.in" ""

# S7's 0.6.1 lock leaves out what the product's engine lock leaves out (python_locks.sh's rule: the
# `#! exclude <name>:` lines, with every dependency only those pull in).
excludes="$(mktemp)"
trap 'rm -f "$excludes"' EXIT
sed -n 's/^#! exclude \([A-Za-z0-9][A-Za-z0-9._-]*\):.*$/\1/p' native/packaging/requirements-engine.in > "$excludes"
if [ ! -s "$excludes" ]; then
  echo "compile_lock.sh: no '#! exclude <name>:' line in native/packaging/requirements-engine.in" >&2
  exit 1
fi
lock "$here/spike-lock-061-cp313-win.txt" "$here/spike-requirements-061-cp313-win.in" "--excludes $excludes"

exit "$failed"
