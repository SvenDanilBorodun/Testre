#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Spike S4's lock (spec B, B05): CPython 3.13, Windows x86-64, hashed, binary wheels only, compiled
# with the ONE uv the repository pins (.github/scripts/uv-requirements.txt), as stack/compile_lock.sh
# compiles S7's and S16's. Spike-only.
#
#   native/spikes/windows/sandbox/compile_s4_lock.sh write   regenerate after the input changed
#   native/spikes/windows/sandbox/compile_s4_lock.sh check   fail when the lock differs from its input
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
  echo "compile_s4_lock.sh: uv ${want:-?} required (.github/scripts/uv-requirements.txt), found ${have:-none}" >&2
  exit 1
fi

here=native/spikes/windows/sandbox
out="$here/s04-lock-cp313-win.txt"
target="$out"
if [ "$mode" = check ]; then
  target="$(mktemp)"
  if [ -f "$out" ]; then cp "$out" "$target"; fi
fi
"$UV" pip compile "$here/s04-requirements-cp313-win.in" --quiet --generate-hashes --only-binary :all: \
  --python-version 3.13 --python-platform x86_64-pc-windows-msvc \
  --custom-compile-command "$here/compile_s4_lock.sh write" \
  -o "$target"
if [ "$mode" = check ]; then
  status=0
  if ! diff -u "$out" "$target"; then
    echo "compile_s4_lock.sh: $out does not match its input; run $here/compile_s4_lock.sh write" >&2
    status=1
  fi
  rm -f "$target"
  exit "$status"
fi
echo "wrote $out"
