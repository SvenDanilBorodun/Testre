#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Sourced by build.sh and sign_release.sh (spec B, B03): where a path really leads, and whether it
# lies inside the repository's git work tree. Keys belong on their medium, never in the work tree
# (owner Q-B3). Bash 3.2 (macOS) and later; no command here prints a path it is given.

# bp_physical_path <path>: the path with every symlink followed (the file's and its folders');
# fails when it does not exist.
bp_physical_path() {
    local path="$1" link dir n=0
    while [ -L "$path" ]; do
        n=$((n + 1))
        [ "$n" -le 40 ] || return 1
        link=$(readlink "$path") || return 1
        case "$link" in
            /*) path="$link" ;;
            *) path="$(dirname "$path")/$link" ;;
        esac
    done
    [ -e "$path" ] || return 1
    dir=$(cd -P "$(dirname "$path")" 2>/dev/null && pwd -P) || return 1
    printf '%s/%s\n' "$dir" "$(basename "$path")"
}

# bp_work_tree <dir>: the physical top of the git work tree holding dir (the repository root
# three levels up when git cannot tell).
bp_work_tree() {
    local top
    top=$(git -C "$1" rev-parse --show-toplevel 2>/dev/null) || top="$1/../../.."
    (cd -P "$top" && pwd -P)
}

# bp_inside <physical path> <physical dir>: true when the path lies inside the dir.
bp_inside() {
    case "$1/" in
        "$2"/*) return 0 ;;
        *) return 1 ;;
    esac
}
