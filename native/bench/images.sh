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
# „p7" is a bench image with a key of its own, and its signed updates beside it (images/p7/updates): the key is made here, outside the
# repository, signs them, and is deleted before the script ends. No update made later goes onto that image, and none has to.
# „prod" carries the owner's two committed public keys as soon as they are there; until then a scratch key that has no private half.
#
#   native/bench/images.sh [name ...]      (default: all of them)
set -euo pipefail

HERE=$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
BUILD="$HERE/../firmware/hat_a/build.sh"
OUT="$HERE/images"
CHECKS=(--check-repro --map-check --check-key)
SCRATCH=(--scratch-key)
KEYS="$HERE/../firmware/keys"
SESSION=""
trap '[ -z "$SESSION" ] || rm -rf "$SESSION"' EXIT

names=("$@")
[ "${#names[@]}" -gt 0 ] || names=(diag prod bench-50 bench-150 bench-0 bench-254 bench-254t p7)
for name in "${names[@]}"; do
    case "$name" in
        diag) args=(--variant diag "${SCRATCH[@]}" "${CHECKS[@]}" --qemu-vectors) ;;
        prod)
            args=(--variant prod "${CHECKS[@]}" --qemu-vectors --qemu-board)
            [ -f "$KEYS/release_pub.pem" ] && [ -f "$KEYS/provision_authority_pub.pem" ] || args+=("${SCRATCH[@]}")
            ;;
        bench-*[0-9]) args=(--variant bench "${SCRATCH[@]}" "${CHECKS[@]}" --acceleration "${name#bench-}") ;;
        bench-*[0-9]t) number="${name#bench-}"; args=(--variant bench "${SCRATCH[@]}" "${CHECKS[@]}" --acceleration "${number%t}" --tracker) ;;
        p7)
            SESSION=$(umask 077 && mktemp -d "${TMPDIR:-/tmp}/bp_p7.XXXXXX")
            (umask 077 && openssl ecparam -name prime256v1 -genkey -noout -out "$SESSION/key.pem")
            openssl ec -in "$SESSION/key.pem" -pubout -out "$SESSION/pub.pem" 2>/dev/null
            args=(--variant bench --bench-key "$SESSION/pub.pem" "${CHECKS[@]}")
            "$BUILD" --variant bench --bench-key "$SESSION/pub.pem" --fail-self-test
            cp "$HERE/../firmware/hat_a/build/bench/edubotics_hat_a.bin" "$SESSION/failing.bin"
            ;;
        *) echo "images.sh: no image is called $name" >&2; exit 64 ;;
    esac
    "$BUILD" "${args[@]}"
    rm -rf "${OUT:?}/$name"
    mkdir -p "$OUT"
    cp -R "$HERE/../firmware/hat_a/build/${args[1]}" "$OUT/$name"
    if [ "$name" = p7 ]; then
        python3 "$HERE/p7_ota_power_cut.py" --prepare --image "$OUT/p7/edubotics_hat_a.bin" --fail-image "$SESSION/failing.bin" \
            --key "$SESSION/key.pem" --images "$OUT/p7/updates"
        rm -rf "$SESSION"
        SESSION=""
    fi
    echo "images.sh: $OUT/$name"
done
