#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Sign a HAT (A) firmware image, on the owner's machine, from the key's own medium (spec B, B03;
# D-B19, owner Q-B3). The key never moves: the HOST's openssl signs with it (a passphrase-protected
# PEM prompts for its passphrase), sig_der_to_raw.py turns the DER into r‖s, and only the public
# key, the unsigned image and the raw signature enter the pinned container, where espsecure
# assembles the signed image and verifies it. The key's path is used by exactly one command and
# printed nowhere; the temporary files (umask 077) hold the signature and a copy of the image with
# what build.sh left beside it: that copy is checked, signed, verified and recorded, so a build that
# lands while openssl waits for the passphrase changes nothing.
#
#   sign_release.sh --channel bench --image <build/bench/edubotics_hat_a.bin> --key <path on the medium>
#   sign_release.sh --channel pilot --image <build/prod/edubotics_hat_a.bin> --key <path on the medium>
#   sign_release.sh --print-upload <build number> | --upload-done <build number>
#   sign_release.sh --self-test
#
# The bench channel signs bench images built with a bench key (P7's update images). The pilot
# channel signs prod images with the release key, for schools: tools/fwsign.py and tools/pilot_gate.py
# say when. It writes native/firmware/releases/<n>/SIGNED-MANIFEST.json (commit it), keeps the signed
# file under build/release/ and prints the owner's upload command, again with --print-upload; after the
# upload --upload-done deletes the file.
# Exit: 0 signed and verified; 2 custody refusal (CI, a key inside the repository, no key);
# 3 policy refusal (the image or its manifest); 1 a step failed; 64 usage.
# Host ECDSA signatures are randomised: two signings of one image differ, so keep the signed file.
set -u
umask 077

IMAGE_REF="espressif/idf@sha256:2b4f966c37eaedc19542b0637a5f850b2eff9478d8e858192aa0073d92c2dc91"

WORK=""
cleanup() { [ -z "$WORK" ] || rm -rf "$WORK"; }
trap cleanup EXIT

say() { printf 'sign_release.sh: %s\n' "$*" >&2; }
refuse() {
    local code="$1"
    shift
    say "$*"
    exit "$code"
}

# No CI run ever signs, before anything else is read (owner Q-B3).
if [ -n "${CI:-}" ] || [ -n "${GITHUB_ACTIONS:-}" ]; then
    refuse 2 "refused: no CI run ever signs or holds a signing key (owner Q-B3)"
fi

HERE=$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
# shellcheck source=keypath.sh
. "$HERE/keypath.sh"
TOP=$(bp_work_tree "$HERE")

usage() {
    say "usage: sign_release.sh --channel bench|pilot --image <unsigned.bin> --key <path> |"
    say "       --print-upload <build number> | --upload-done <build number> | --self-test"
    exit 64
}

run_container() {
    # Mounts only what the caller names; never an environment variable, never the key.
    docker run --rm "$@"
}

SELF_CHECK='
import hashlib, sys
sys.path.insert(0, "/in")
import fwcheck
def read(name):
    with open("/t/" + name, "rb") as fh:
        return fh.read()
data, pem, other = read("out/signed.bin"), read("pub.pem"), read("other_pub.pem")
def manifest(data, pem):
    return dict(schema=fwcheck.SCHEMA, board="hat_a", variant="prod", channel="pilot", build_number=7, protocol=1,
                fw_version="b7-prod", commit="0" * 40, unsigned_sha256=hashlib.sha256(data[:-68]).hexdigest(),
                signed_sha256=hashlib.sha256(data).hexdigest(), signed_size=len(data), signature_scheme=fwcheck.SCHEME,
                key_sha256=fwcheck.key_sha256(pem), release_tag=fwcheck.release_tag(7), asset_name=fwcheck.asset_name(7))
fwcheck.verify_signed_image(data, manifest(data, pem), pem, 1)
flipped = data[:1000] + bytes([data[1000] ^ 1]) + data[1001:]
for bad, key in ((flipped, pem), (data, other)):
    try:
        fwcheck.verify_signed_image(bad, manifest(bad, key), key)
    except fwcheck.NotTheImage as exc:
        assert "signature" in str(exc), exc
    else:
        raise SystemExit("accepted")
'

self_test() {
    local t pass good bad
    exec </dev/null # nobody is asked here; openssl looks at its input all the same and gives up when that is a socket
    command -v openssl >/dev/null 2>&1 || refuse 1 "openssl is not installed"
    command -v docker >/dev/null 2>&1 || refuse 1 "docker is not installed"
    WORK=$(mktemp -d "${TMPDIR:-/tmp}/bp_selftest.XXXXXX") || refuse 1 "no temporary directory"
    WORK=$(cd -P "$WORK" && pwd -P)
    t="$WORK"
    bp_inside "$t" "$TOP" && refuse 2 "the temporary directory lies inside the repository"
    pass=$(openssl rand -hex 24) || refuse 1 "openssl rand failed"
    export BP_SELFTEST_PASS="$pass"
    # A throwaway passphrase-protected key pair and a second public key, outside the repository.
    openssl ecparam -name prime256v1 -genkey -noout 2>"$t/openssl.log" |
        openssl ec -aes256 -passout env:BP_SELFTEST_PASS -out "$t/key.pem" 2>>"$t/openssl.log" ||
        { tail -3 "$t/openssl.log" >&2; refuse 1 "self-test: openssl could not make the throwaway key"; }
    openssl ec -in "$t/key.pem" -passin env:BP_SELFTEST_PASS -pubout -out "$t/pub.pem" 2>>"$t/openssl.log" ||
        { tail -3 "$t/openssl.log" >&2; refuse 1 "self-test: openssl could not write the public half"; }
    openssl ecparam -name prime256v1 -genkey -noout 2>>"$t/openssl.log" |
        openssl ec -pubout -out "$t/other_pub.pem" 2>>"$t/openssl.log" ||
        { tail -3 "$t/openssl.log" >&2; refuse 1 "self-test: openssl could not make the second key"; }
    # As long as fwcheck.py needs it: an image's first byte, noise, our description (prod b7, HAT (A), protocol 1), noise.
    { printf '\351'; head -c 287 /dev/urandom; printf 'EDBD\007\000\000\000\001\001\001\001\000\000\000\000'
      head -c 4096 /dev/urandom; } >"$t/data.bin"
    # The real path: host openssl → sig_der_to_raw.py → espsecure assembles → espsecure verifies.
    openssl dgst -sha256 -sign "$t/key.pem" -passin env:BP_SELFTEST_PASS -out "$t/sig.der" "$t/data.bin" ||
        refuse 1 "openssl could not sign"
    unset BP_SELFTEST_PASS
    python3 "$HERE/sig_der_to_raw.py" "$t/sig.der" "$t/sig.raw" || refuse 1 "DER → r‖s failed"
    mkdir "$t/out"
    run_container -v "$t/pub.pem:/in/pub.pem:ro" -v "$t/data.bin:/in/image.bin:ro" -v "$t/sig.raw:/in/sig.raw:ro" \
        -v "$t/out:/out" "$IMAGE_REF" espsecure sign-data --version 1 --pub-key /in/pub.pem \
        --signature /in/sig.raw --output /out/signed.bin /in/image.bin >"$t/sign.log" 2>&1 ||
        { tail -5 "$t/sign.log" >&2; refuse 1 "espsecure could not assemble the signed file"; }
    python3 "$HERE/tools/fwsign.py" layout --data "$t/data.bin" --signed "$t/out/signed.bin" || refuse 1 "layout"
    good=$(run_container -v "$t/pub.pem:/in/pub.pem:ro" -v "$t/out:/out:ro" "$IMAGE_REF" espsecure verify-signature \
        --version 1 --keyfile /in/pub.pem /out/signed.bin 2>&1)
    bad=$(run_container -v "$t/other_pub.pem:/in/pub.pem:ro" -v "$t/out:/out:ro" "$IMAGE_REF" espsecure \
        verify-signature --version 1 --keyfile /in/pub.pem /out/signed.bin 2>&1)
    case "$good" in
        *"Signature is valid"*) echo "self-test: the signing key's public half: Signature is valid." ;;
        *) printf '%s\n' "$good" | tail -5 >&2; refuse 1 "self-test FAILED: the matching key did not verify" ;;
    esac
    case "$bad" in
        *"Signature is not valid"*) echo "self-test: another public key: Signature is not valid." ;;
        *) printf '%s\n' "$bad" | tail -5 >&2; refuse 1 "self-test FAILED: a foreign key did not refuse" ;;
    esac
    # The signed file of a pilot, by the check the installer's build makes: espsecure's real output, our manifest.
    run_container -v "$t:/t:ro" -v "$TOP/native/protocol/edubotics_boardproto/fwcheck.py:/in/fwcheck.py:ro" "$IMAGE_REF" \
        python3 -c "$SELF_CHECK" >"$t/fwcheck.log" 2>&1 ||
        { tail -5 "$t/fwcheck.log" >&2; refuse 1 "self-test FAILED: fwcheck.py"; }
    echo "self-test: fwcheck.py accepts it, and neither a flipped byte nor the other key."
    echo "self-test: passed (the throwaway keys are deleted)"
}

CHANNEL=""
IMAGE=""
KEY=""
SELF_TEST=0
UPLOAD=()
while [ $# -gt 0 ]; do
    case "$1" in
        --channel) [ $# -ge 2 ] || usage; CHANNEL="$2"; shift 2 ;;
        --image) [ $# -ge 2 ] || usage; IMAGE="$2"; shift 2 ;;
        --key) [ $# -ge 2 ] || usage; KEY="$2"; shift 2 ;;
        --print-upload) [ $# -ge 2 ] || usage; UPLOAD=(--build "$2"); shift 2 ;;
        --upload-done) [ $# -ge 2 ] || usage; UPLOAD=(--build "$2" --done); shift 2 ;;
        --self-test) SELF_TEST=1; shift ;;
        *) usage ;;
    esac
done

if [ "$SELF_TEST" = 1 ]; then
    self_test
    exit 0
fi

if [ "${#UPLOAD[@]}" -gt 0 ]; then
    python3 "$HERE/tools/fwsign.py" upload "${UPLOAD[@]}"
    exit $?
fi

# Custody: a key given, existing, and outside the work tree (symlinks followed), before anything is read.
[ -n "$KEY" ] || refuse 2 "no --key: mount the key's medium and name the key on it"
KEY_REAL=$(bp_physical_path "$KEY") || refuse 2 "the key does not exist (is its medium mounted?)"
if bp_inside "$KEY_REAL" "$TOP"; then
    refuse 2 "refused: the key lies inside the repository's work tree; it belongs on its medium"
fi
echo "key: (outside the repository)"

case "$CHANNEL" in
    bench | pilot) ;;
    *) usage ;;
esac
[ -n "$IMAGE" ] || usage
IMAGE_REAL=$(bp_physical_path "$IMAGE") || refuse 3 "no such image"

WORK=$(mktemp -d "${TMPDIR:-/tmp}/bp_sign.XXXXXX") || refuse 1 "no temporary directory"
WORK=$(cd -P "$WORK" && pwd -P)
T="$WORK"

# From here on the copy, never the build folder again.
NAME=$(basename "$IMAGE_REAL")
mkdir "$T/in" || refuse 1 "cannot copy the image"
python3 "$HERE/tools/fwsign.py" take --image "$IMAGE_REAL" --out "$T/in"
rc=$?
[ "$rc" = 0 ] || exit "$rc"
COPY="$T/in/$NAME"

# Policy, before signing: the image is the one its manifest describes, built for this channel.
python3 "$HERE/tools/fwsign.py" check --channel "$CHANNEL" --image "$COPY" \
    --release-pub "$TOP/native/firmware/keys/release_pub.pem" --pub-out "$T/pub.pem"
rc=$?
[ "$rc" = 0 ] || exit "$rc"

if [ "$CHANNEL" = pilot ]; then
    OUTDIR="$T/out" # fwsign.py keeps it once everything has been checked
else
    OUTDIR="$(dirname "$IMAGE_REAL")/signed-$CHANNEL"
    [ ! -e "$OUTDIR" ] || refuse 3 "$OUTDIR exists: keep the signed image until its upload is confirmed, or remove it"
fi
mkdir "$OUTDIR" || refuse 1 "cannot create the output folder"

# The one use of the key: the host signs (openssl prompts for the passphrase).
openssl dgst -sha256 -sign "$KEY" -out "$T/sig.der" "$COPY" || refuse 1 "openssl could not sign"
python3 "$HERE/sig_der_to_raw.py" "$T/sig.der" "$T/sig.raw" || refuse 1 "DER → r‖s failed"

run_container -v "$T/pub.pem:/in/pub.pem:ro" -v "$COPY:/in/image.bin:ro" -v "$T/sig.raw:/in/sig.raw:ro" \
    -v "$OUTDIR:/out" "$IMAGE_REF" espsecure sign-data --version 1 --pub-key /in/pub.pem --signature /in/sig.raw \
    --output "/out/$NAME" /in/image.bin >"$T/sign.log" 2>&1 ||
    { tail -5 "$T/sign.log" >&2; refuse 1 "espsecure could not assemble the signed image"; }
verify=$(run_container -v "$T/pub.pem:/in/pub.pem:ro" -v "$OUTDIR:/out:ro" "$IMAGE_REF" espsecure verify-signature \
    --version 1 --keyfile /in/pub.pem "/out/$NAME" 2>&1)
case "$verify" in
    *"Signature is valid"*) ;;
    *) printf '%s\n' "$verify" | tail -5 >&2; refuse 1 "the signed image does not verify against its own key" ;;
esac
if [ "$CHANNEL" = pilot ]; then
    kept=$(python3 "$HERE/tools/fwsign.py" record --channel pilot --image "$COPY" --signed "$OUTDIR/$NAME") ||
        refuse 1 "could not write the release's SIGNED-MANIFEST.json"
    build=${kept##*-b}
    build=${build%.bin}
    # What the installer's build will ask, of the file as it is kept.
    run_container -v "$TOP/native/protocol/edubotics_boardproto/fwcheck.py:/in/fwcheck.py:ro" -v "$kept:/in/signed.bin:ro" \
        -v "$TOP/native/firmware/releases/$build/SIGNED-MANIFEST.json:/in/manifest.json:ro" -v "$T/pub.pem:/in/pub.pem:ro" \
        "$IMAGE_REF" python3 /in/fwcheck.py /in/signed.bin /in/manifest.json /in/pub.pem >"$T/check.log" 2>&1 ||
        { tail -5 "$T/check.log" >&2; refuse 1 "the kept file is not what its manifest says: remove both, never upload it"; }
    echo "signed and verified: $kept"
    echo "commit native/firmware/releases/$build/SIGNED-MANIFEST.json, and upload:"
    python3 "$HERE/tools/fwsign.py" upload --build "$build"
    echo "then: sign_release.sh --upload-done $build"
    exit 0
fi
python3 "$HERE/tools/fwsign.py" record --channel "$CHANNEL" --image "$COPY" --signed "$OUTDIR/$NAME" \
    --out "$OUTDIR/SIGNED-MANIFEST.json" >/dev/null || refuse 1 "could not write SIGNED-MANIFEST.json"
echo "signed and verified: $OUTDIR/$NAME (SIGNED-MANIFEST.json beside it)"
