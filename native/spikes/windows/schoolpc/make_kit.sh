#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Build the school-PC spike kit (spec B, B04): ONE zip of a COMMIT — the spikes and exactly the
# repository files they read (the server package, the two smoke scripts, the GUI's camera module, the code
# runner's Java tree, and native/protocol/reference_paths.py, which names them) —
# with the commit written into it as native/spikes/windows/schoolpc/KIT-COMMIT, so every school-PC
# record names the code it ran. Needs git >= 2.39 (--add-virtual-file) and python3 (the check).
#
#   native/spikes/windows/schoolpc/make_kit.sh [out.zip]     (default: edubotics-spikes-kit.zip)
set -euo pipefail

out="${1:-edubotics-spikes-kit.zip}"
case "$out" in /*) ;; *) out="$PWD/$out" ;; esac
cd "$(git rev-parse --show-toplevel)"

if ! git diff --quiet HEAD -- native/spikes native/protocol/reference_paths.py; then
  echo "make_kit.sh: native/spikes or reference_paths.py has uncommitted changes; a kit is built from a commit" >&2
  exit 1
fi
commit="$(git rev-parse HEAD)"

# The virtual file's path is given WITH the prefix (git 2.54 does not prefix it); the check below
# fails the build if a git version ever places it anywhere else.
kit_commit="edubotics-spikes/native/spikes/windows/schoolpc/KIT-COMMIT"
git archive --format=zip --prefix=edubotics-spikes/ \
  --add-virtual-file="$kit_commit:$commit" \
  -o "$out" "$commit" -- \
  native/spikes \
  native/protocol/reference_paths.py \
  physical_ai_tools/physical_ai_server/physical_ai_server \
  .github/scripts/daten_smoke.py \
  .github/scripts/record_fsm_smoke.py \
  robotis_ai_setup/gui/app \
  robotis_ai_setup/docker/code_runner/runner/java

python3 - "$out" "$kit_commit" "$commit" <<'PY'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    if z.read(sys.argv[2]).decode().strip() != sys.argv[3]:
        sys.exit("make_kit.sh: KIT-COMMIT does not name the commit")
PY

if command -v sha256sum >/dev/null 2>&1; then sum="$(sha256sum "$out" | awk '{print $1}')"
else sum="$(shasum -a 256 "$out" | awk '{print $1}')"; fi
echo "kit: $out"
echo "commit: $commit"
echo "sha256: $sum"
