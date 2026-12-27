#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Build the HAT (A) firmware in the digest-pinned ESP-IDF v6.1.1 image (spec B, B03; D-B3).
# Locally, and in CI: ci.yml's firmware-build job runs the bench variant with --scratch-key and every check
# when a change touches native/firmware/ or native/protocol/ (owner Q8, 2026-12-15, OWNER-FW-CI). Never with a
# signing key (owner Q-B3).
#
#   build.sh --variant prod|bench|diag [--check-repro] [--map-check] [--check-key] [--qemu-vectors]
#            [--qemu-board | --flash-images] [--scratch-key | --bench-key <public key>] [--acceleration <0..254>] [--tracker]
#            [--fail-self-test] [--update-cuts <n>] [--update-seed <n>]
#
# --flash-images leaves build/<variant>/qemu/{shipped,hooked}.bin for native/tests/test_whole_chain.py (ci.yml's whole-chain
# job) without judging the image; --qemu-board leaves them as well.
#
# --acceleration and --tracker are for the bench variant alone (the motion gates X1, X4, X5, X8): another
# Acceleration with every goal, the target tracker switched on; so is --fail-self-test (P7): an image that refuses itself
# on trial. The image's version names them (b1-bench-254t, b1-bench-x).
#
# --qemu-board also takes the image through its own update and cuts the power in it, 8 times, or --update-cuts times, at
# writes drawn by a seed that the manifest names (--update-seed: the same cuts again).
#
# The verification key compiled into the image (CONFIG_SECURE_BOOT_VERIFICATION_KEY; checked on
# update only, owner R2): prod and diag take native/firmware/keys/release_pub.pem, or, until the
# owner has committed it, --scratch-key — a throwaway public key whose private half is never
# written (it exists only in a pipe), in a temporary folder outside the repository; sign_release.sh
# refuses such an image. bench takes --bench-key <the bench session's public key> (never committed;
# a path inside the repository is refused). The provisioning authority's public key (the passthrough's gate, B10) goes the
# same way: native/firmware/keys/provision_authority_pub.pem, a second scratch key, or the bench session's key.
# The outputs land in build/<variant>/ (gitignored):
# the app, bootloader, partition table, OTA data, flash_args, the resolved sdkconfig, the map, logs
# and BUILD-MANIFEST.json, which records every check's outcome. Exit 0 only when every check asked
# for passed.
set -euo pipefail

IMAGE_REF="espressif/idf@sha256:2b4f966c37eaedc19542b0637a5f850b2eff9478d8e858192aa0073d92c2dc91"

say() { printf 'build.sh: %s\n' "$*" >&2; }
die() {
    say "$*"
    exit 2
}
usage() {
    say "usage: build.sh --variant prod|bench|diag [--check-repro] [--map-check] [--check-key] [--qemu-vectors]"
    say "                [--qemu-board | --flash-images] [--scratch-key | --bench-key <public key>] [--acceleration <0..254>] [--tracker]"
    say "                [--fail-self-test] [--update-cuts <n>] [--update-seed <n>]"
    exit 64
}

HERE=$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=keypath.sh
. "$HERE/keypath.sh"
NATIVE=$(cd -P "$HERE/../.." && pwd -P)
TOP=$(bp_work_tree "$HERE")

VARIANT=""
SCRATCH=0
BENCH_KEY=""
CHECKS=()
MOTION=()
while [ $# -gt 0 ]; do
    case "$1" in
        --variant) [ $# -ge 2 ] || usage; VARIANT="$2"; shift 2 ;;
        --check-repro | --map-check | --check-key | --qemu-vectors | --qemu-board | --flash-images) CHECKS+=("$1"); shift ;;
        --update-cuts | --update-seed)
            [ $# -ge 2 ] || usage
            case "$2" in '' | *[!0-9]*) usage ;; esac
            CHECKS+=("$1" "$2"); shift 2 ;;
        --acceleration) [ $# -ge 2 ] || usage; MOTION+=("$1" "$2"); shift 2 ;;
        --tracker | --fail-self-test) MOTION+=("$1"); shift ;;
        --scratch-key) SCRATCH=1; shift ;;
        --bench-key) [ $# -ge 2 ] || usage; BENCH_KEY="$2"; shift 2 ;;
        *) usage ;;
    esac
done
case "$VARIANT" in
    prod | bench | diag) ;;
    *) usage ;;
esac
[ "$SCRATCH" = 0 ] || [ -z "$BENCH_KEY" ] || die "--scratch-key and --bench-key exclude each other"
[ "${#MOTION[@]}" = 0 ] || [ "$VARIANT" = bench ] || die "--acceleration, --tracker and --fail-self-test are for the bench variant only"
for ((i = 0; i < ${#MOTION[@]}; i++)); do
    [ "${MOTION[$i]}" = --acceleration ] || continue
    case "${MOTION[$i + 1]}" in '' | *[!0-9]* | ????*) die "the acceleration is a number from 0 to 254" ;; esac
    [ "${MOTION[$i + 1]}" -le 254 ] || die "the acceleration is a number from 0 to 254"
done

# The key: never a private one, never one that should not be in this image.
KEYDIR=""
cleanup() { [ -z "$KEYDIR" ] || rm -rf "$KEYDIR"; }
trap cleanup EXIT
if [ "$SCRATCH" = 1 ]; then
    KEY_KIND=scratch
    KEYDIR=$(mktemp -d "${TMPDIR:-/tmp}/bp_scratch_key.XXXXXX")
    KEYDIR=$(cd -P "$KEYDIR" && pwd -P)
    bp_inside "$KEYDIR" "$TOP" && die "the temporary key folder lies inside the repository"
    # The private halves live only in these pipes; only the public halves are written.
    for name in pub authority_pub; do
        openssl ecparam -name prime256v1 -genkey -noout 2>/dev/null |
            openssl ec -pubout -out "$KEYDIR/$name.pem" 2>/dev/null || die "openssl could not make the scratch keys"
    done
    KEYFILE="$KEYDIR/pub.pem"
    AUTHFILE="$KEYDIR/authority_pub.pem"
elif [ -n "$BENCH_KEY" ]; then
    [ "$VARIANT" = bench ] || die "--bench-key is for the bench variant only (prod and diag carry the release key)"
    KEY_KIND=bench
    KEYFILE=$(bp_physical_path "$BENCH_KEY") || die "no such bench key"
    bp_inside "$KEYFILE" "$TOP" && die "the bench key lies inside the repository: it is never committed"
    AUTHFILE="$KEYFILE"
else
    [ "$VARIANT" != bench ] || die "the bench variant needs --bench-key <public key> (or --scratch-key)"
    KEY_KIND=release
    KEYFILE="$NATIVE/firmware/keys/release_pub.pem"
    AUTHFILE="$NATIVE/firmware/keys/provision_authority_pub.pem"
    [ -f "$KEYFILE" ] || die "native/firmware/keys/release_pub.pem is not committed yet: use --scratch-key"
    [ -f "$AUTHFILE" ] || die "native/firmware/keys/provision_authority_pub.pem is not committed yet: use --scratch-key"
fi
if grep -q "PRIVATE" "$KEYFILE" "$AUTHFILE"; then
    die "that is a private key: only a public key is ever compiled into the firmware"
fi

command -v docker >/dev/null 2>&1 || die "docker is not installed"
BUILD_NUMBER=$(tr -d '[:space:]' <"$HERE/BUILD_NUMBER")
case "$BUILD_NUMBER" in '' | *[!0-9]*) die "BUILD_NUMBER is not a number" ;; esac
GIT_SHA=$(git -C "$TOP" rev-parse HEAD)
COMMIT="$GIT_SHA"
[ -z "$(git -C "$TOP" status --porcelain -- native)" ] || COMMIT="$GIT_SHA-dirty"

OUT="$HERE/build/$VARIANT"
case "$OUT" in
    */native/firmware/hat_a/build/prod | */native/firmware/hat_a/build/bench | */native/firmware/hat_a/build/diag) ;;
    *) die "unexpected output folder" ;;
esac
rm -rf "$OUT"
mkdir -p "$OUT"

say "variant $VARIANT${MOTION[*]:+ ${MOTION[*]}}, build $BUILD_NUMBER, key $KEY_KIND, commit $COMMIT, checks: ${CHECKS[*]:-none}"
docker run --rm \
    -v "$NATIVE:/src/native:ro" \
    -v "$KEYFILE:/key/verification_pub.pem:ro" \
    -v "$AUTHFILE:/key/authority_pub.pem:ro" \
    -v "$OUT:/out" \
    -e "BP_HOST_UID=$(id -u)" -e "BP_HOST_GID=$(id -g)" \
    "$IMAGE_REF" \
    python3 /src/native/firmware/hat_a/tools/fwbuild.py --variant "$VARIANT" --build-number "$BUILD_NUMBER" \
    --git-sha "$GIT_SHA" --commit "$COMMIT" --key-kind "$KEY_KIND" ${MOTION[@]+"${MOTION[@]}"} \
    ${CHECKS[@]+"${CHECKS[@]}"}
say "outputs and BUILD-MANIFEST.json in $OUT"
