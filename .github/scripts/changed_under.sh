#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# The decide step of ci.yml's firmware-build and whole-chain: did this event change anything under the given paths?
#
#   EVENT_NAME, HEAD_SHA, BASE_SHA, BEFORE_SHA (the event's own), GITHUB_OUTPUT; changed_under.sh <path> ...
#
# Writes build=true or build=false. In doubt it is true. robotis_ai_setup/tests/test_ci_firmware_build.py runs it for both
# jobs against a real git history.
set -euo pipefail

[[ $# -gt 0 ]] || { echo "changed_under.sh: no path given" >&2; exit 2; }
base=""
case "$EVENT_NAME" in
    pull_request)
        base="$(git merge-base "$BASE_SHA" "$HEAD_SHA" 2>/dev/null || true)" ;;
    push)
        if [[ -n "$BEFORE_SHA" && ! "$BEFORE_SHA" =~ ^0+$ ]] && git cat-file -e "$BEFORE_SHA^{commit}" 2>/dev/null; then
            base="$BEFORE_SHA"
        fi ;;
esac
if [[ -z "$base" ]]; then
    # No base to diff against (a new branch, a force push): build.
    build=true
else
    # git's own answer, no pipe: exit 0 = nothing changed under these paths, 1 = a change, anything
    # else (git failed) = build. A `grep -q` behind a pipe made git die of SIGPIPE on a large diff,
    # which `pipefail` read as "no change" (RVC-1). --no-renames: a file moved out of a folder is a
    # deletion there; the pathspecs match whole directory names (native/firmwarex/ is not one).
    rc=0
    git diff --quiet --no-renames "$base" "$HEAD_SHA" -- "$@" || rc=$?
    if [[ "$rc" -eq 0 ]]; then build=false; else build=true; fi
fi
echo "build=$build" >> "$GITHUB_OUTPUT"
echo "build=$build (base: ${base:-none})"
