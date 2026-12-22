#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# The ONE command that builds a development venv of the native stack on a workstation (spec C,
# C4-01): `.venv-native` at the repository root, CPython 3.13, LeRobot 0.6.1 and exactly the
# packages and versions of the Linux locks (requirements-engine.linux.lock and
# requirements-test.linux.lock), installed with --no-deps like every install of the curated set,
# on the CPython patch native/packaging/python.pin names, and ONE .pth naming the native app's import
# roots (native/packaging/import_roots.py), so `python -I -m edubotics_robot` resolves in it as on the
# staged base (C4-05).
# This is what every "a venv with LeRobot 0.5.1" of spec C means (C5-00 moved the engine to 0.6.1).
#
#   bash native/packaging/make_dev_venv.sh           build (or rebuild) .venv-native
#   .venv-native/bin/python -m pytest native/tests   run the native tests on it
#
# For development only: never used by CI or by a build. It installs WITHOUT hashes (a macOS or
# Windows workstation needs other wheels than the lock's Linux ones) and drops PyTorch's `+cpu`
# label (macOS wheels have none), so it proves nothing about the shipped bytes; the proof workflow
# does (.github/workflows/native-proof.yml). The repository's pinned uv
# (.github/scripts/uv-requirements.txt) creates the venv and installs; when that CPython patch is
# not on the machine, uv fetches its own python-build-standalone build of it. The venv writes its
# own .gitignore.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

UV="${UV:-uv}"
want="$(sed -n 's/^uv==\([0-9.]*\)$/\1/p' .github/scripts/uv-requirements.txt)"
have="$("$UV" --version | awk '{print $2}')"
if [ -z "$want" ] || [ "$have" != "$want" ]; then
  echo "make_dev_venv.sh: uv ${want:-?} required (.github/scripts/uv-requirements.txt), found ${have:-none}" >&2
  exit 1
fi

venv=.venv-native
pins="$(mktemp)"
trap 'rm -f "$pins"' EXIT
# name==version of both Linux locks, without hashes and without a `+local` label.
sed -n 's/^\([A-Za-z0-9][A-Za-z0-9._-]*==[^ +]*\)\(+[^ ]*\)\{0,1\} \\$/\1/p' \
  native/packaging/requirements-engine.linux.lock native/packaging/requirements-test.linux.lock \
  | sort -u > "$pins"
if ! grep -q '^lerobot==' "$pins"; then
  echo "make_dev_venv.sh: no lerobot pin read from the Linux locks" >&2
  exit 1
fi

# The CPython patch the product's base pins (python.pin; the proof workflow's Linux leg runs it too).
version="$(sed -n 's/^  "version": "\(3\.13\.[0-9]*\)",$/\1/p' native/packaging/python.pin)"
if [ -z "$version" ]; then
  echo "make_dev_venv.sh: no 3.13.x version read from native/packaging/python.pin" >&2
  exit 1
fi
"$UV" venv --python "$version" --clear "$venv"
py="$venv/bin/python"
if [ ! -x "$py" ]; then py="$venv/Scripts/python.exe"; fi   # a Windows workstation (Git Bash)
"$UV" pip install --python "$py" --no-deps --only-binary :all: -r "$pins"
"$py" -I native/packaging/import_roots.py --write-pth
"$py" -c 'import lerobot, sys; print(f"{sys.argv[1]}: Python {sys.version.split()[0]}, LeRobot {lerobot.__version__}")' \
  "$venv"
