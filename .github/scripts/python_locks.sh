#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# The hash-locked Python requirement files (E1, 2026-11-11). Every place that
# installs the cloud API's or the Windows GUI build's dependencies installs ONLY
# a lock written here, with `pip install --require-hashes`:
#   robotis_ai_setup/cloud_training_api/Dockerfile        (the production image)
#   .github/workflows/railway-deploy-cloud-api.yml        (W2's import probe)
#   .github/workflows/installer-build.yml                 (the EduBotics.exe build W5 calls)
#   .github/workflows/ci.yml::python-locks                (uv itself)
#   native/packaging/stage_base.ps1                       (the native app's site directories,
#                                                          C7-01's build and the proof's Windows leg)
#   .github/workflows/native-proof.yml                    (the proof's Linux leg and its fence)
#
#   .github/scripts/python_locks.sh write   regenerate the locks after an input changed
#   .github/scripts/python_locks.sh check   ci.yml::python-locks: fail when a lock differs
#
# A lock is `uv pip compile --generate-hashes` for exactly one interpreter and
# platform. uv keeps the versions an existing output file already pins, so
# `write` changes only what an input changed, and `check` (which compiles into
# a copy of the committed lock) reproduces it byte for byte until an input
# moves: a requirements.txt edited without `write` (a Dependabot bump
# included) stays red until its lock is regenerated in the same change. To move
# a transitive dependency on purpose, delete its entry from the lock and run
# `write`.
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
  echo "python_locks.sh: uv ${want:-?} required (.github/scripts/uv-requirements.txt), found ${have:-none}" >&2
  exit 1
fi

failed=0

# lock OUTPUT PYTHON PLATFORM EXTRA_FLAGS INPUT...
lock() {
  local out="$1" py="$2" platform="$3" extra="$4"
  shift 4
  local target="$out"
  if [ "$mode" = check ]; then
    target="$(mktemp)"
    cp "$out" "$target"
  fi
  # shellcheck disable=SC2086  # $extra is a list of flags (possibly empty)
  "$UV" pip compile "$@" --quiet --generate-hashes \
    --python-version "$py" --python-platform "$platform" $extra \
    --custom-compile-command ".github/scripts/python_locks.sh write" \
    -o "$target"
  if [ "$mode" = check ]; then
    if ! diff -u "$out" "$target"; then
      echo "::error file=$out::$out does not match its input; run .github/scripts/python_locks.sh write"
      failed=1
    fi
    rm -f "$target"
  else
    echo "wrote $out"
  fi
}

# The cloud API: the production image's interpreter (python:3.12-slim, x86_64).
lock robotis_ai_setup/cloud_training_api/requirements.lock 3.12 x86_64-manylinux_2_28 "" \
  robotis_ai_setup/cloud_training_api/requirements.txt

# The EduBotics.exe build (installer-build.yml: windows-2025, Python 3.11).
# setuptools is left out: PyInstaller needs one, and the build uses the runner's
# own (bundled with Python 3.11, as every installer up to v2.37.0 did); an
# upgraded setuptools would change what PyInstaller bundles into the .exe.
lock robotis_ai_setup/gui/requirements.lock 3.11 x86_64-pc-windows-msvc "--no-emit-package setuptools" \
  robotis_ai_setup/gui/requirements.txt robotis_ai_setup/gui/requirements-build.txt

# The build backend of requirements.lock's one source-only package (proxy_tools).
lock robotis_ai_setup/gui/requirements-build-backend.lock 3.11 x86_64-pc-windows-msvc "" \
  robotis_ai_setup/gui/requirements-build-backend.txt

# uv itself, for ci.yml::python-locks (ubuntu-26.04, Python 3.12).
lock .github/scripts/uv-requirements.lock 3.12 x86_64-manylinux_2_28 "" \
  .github/scripts/uv-requirements.txt

# The native app (spec C, C4-01): CPython 3.13, wheels only. The product's site directories
# are the Windows locks; the Linux locks serve the proof workflow's Linux leg
# (.github/workflows/native-proof.yml). The engine is a CURATED set: every `#! exclude <name>:`
# line of requirements-engine.in leaves that package, and every dependency only it pulls in,
# out of the resolution (`--excludes`), so its locks install with `pip install --no-deps`.
# On Linux `--torch-backend cpu` takes torch and torchvision (and nothing else) from PyTorch's
# CPU index; PyPI's Linux torch is the CUDA build. `--torch-backend` is a uv PREVIEW option ("This
# option is in preview and may change in any future release", uv 0.13.13's CLI source): the pinned uv
# (.github/scripts/uv-requirements.txt) and `check` bound the risk, since a uv bump that changes it
# fails `check` before a lock moves. The stable fallback is a pyproject.toml with the CPU index as
# an explicit `[[tool.uv.index]]` and `[tool.uv.sources]` naming torch and torchvision on it.
# A test lock is resolved with its platform's engine lock as constraints, so the packages both
# need share one version; it is written after the engine lock it reads.
excludes="$(mktemp)"
fence_excludes="$(mktemp)"
fence_constraints="$(mktemp)"
trap 'rm -f "$excludes" "$fence_excludes" "$fence_constraints"' EXIT
sed -n 's/^#! exclude \([A-Za-z0-9][A-Za-z0-9._-]*\):.*$/\1/p' native/packaging/requirements-engine.in > "$excludes"
if [ ! -s "$excludes" ]; then
  echo "python_locks.sh: no '#! exclude <name>:' line in native/packaging/requirements-engine.in" >&2
  exit 1
fi

lock native/packaging/requirements-engine.win.lock 3.13 x86_64-pc-windows-msvc \
  "--only-binary :all: --excludes $excludes" \
  native/packaging/requirements-engine.in
lock native/packaging/requirements-engine.linux.lock 3.13 x86_64-manylinux_2_28 \
  "--only-binary :all: --excludes $excludes --torch-backend cpu" \
  native/packaging/requirements-engine.in
lock native/packaging/requirements-capture.win.lock 3.13 x86_64-pc-windows-msvc "--only-binary :all:" \
  native/packaging/requirements-capture.in
lock native/packaging/requirements-test.win.lock 3.13 x86_64-pc-windows-msvc \
  "--only-binary :all: --constraints native/packaging/requirements-engine.win.lock" \
  native/packaging/requirements-test.in
lock native/packaging/requirements-test.linux.lock 3.13 x86_64-manylinux_2_28 \
  "--only-binary :all: --constraints native/packaging/requirements-engine.linux.lock" \
  native/packaging/requirements-test.in

# The cross-version fence's environment (spec C, C5-00; Rule §5): the cloud trainer's packages on the
# CPU, CPython 3.12 like the trainer. Every version is the training lock's (its constraints; PyTorch's
# `+cu126` label dropped, since the CPU index serves `+cpu`), so a new training lock moves this one too.
# `--no-annotate`: an annotation would name the constraints' temporary file, another one every run.
sed -n 's/^#! exclude \([A-Za-z0-9][A-Za-z0-9._-]*\):.*$/\1/p' \
  native/packaging/requirements-reference-lerobot051.in > "$fence_excludes"
sed -n 's/^\([A-Za-z0-9][A-Za-z0-9._-]*==[^+]*\).*$/\1/p' \
  robotis_ai_setup/modal_training/training-lock.txt > "$fence_constraints"
if [ ! -s "$fence_excludes" ] || [ ! -s "$fence_constraints" ]; then
  echo "python_locks.sh: no exclusion or no training-lock version read for the fence's environment" >&2
  exit 1
fi
lock native/packaging/requirements-reference-lerobot051.linux.lock 3.12 x86_64-manylinux_2_28 \
  "--only-binary :all: --excludes $fence_excludes --constraints $fence_constraints --torch-backend cpu --no-annotate" \
  native/packaging/requirements-reference-lerobot051.in

exit "$failed"
