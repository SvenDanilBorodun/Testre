#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Builds every image the bench sittings need, each into a folder of its own: native/bench/images/<name>/ (gitignored), for
# flash_image.py. On the Docker machine, before the first sitting; then copy the folder to the bench computer. build.sh wipes its
# output with every build, so nobody collects them by hand.
#
#   native/bench/images.sh [name ...]      (default: all of them)
set -euo pipefail

HERE=$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
BUILD="$HERE/../firmware/hat_a/build.sh"
OUT="$HERE/images"
CHECKS=(--scratch-key --check-repro --map-check --check-key)

names=("$@")
[ "${#names[@]}" -gt 0 ] || names=(diag prod bench-50 bench-150 bench-0 bench-254 bench-254t)
for name in "${names[@]}"; do
    case "$name" in
        diag) args=(--variant diag "${CHECKS[@]}" --qemu-vectors) ;;
        prod) args=(--variant prod "${CHECKS[@]}" --qemu-vectors --qemu-board) ;;
        bench-*[0-9]) args=(--variant bench "${CHECKS[@]}" --acceleration "${name#bench-}") ;;
        bench-*[0-9]t) number="${name#bench-}"; args=(--variant bench "${CHECKS[@]}" --acceleration "${number%t}" --tracker) ;;
        *) echo "images.sh: no image is called $name" >&2; exit 64 ;;
    esac
    "$BUILD" "${args[@]}"
    rm -rf "${OUT:?}/$name"
    mkdir -p "$OUT"
    cp -R "$HERE/../firmware/hat_a/build/${args[1]}" "$OUT/$name"
    echo "images.sh: $OUT/$name"
done
