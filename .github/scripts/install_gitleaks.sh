#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Install the pinned gitleaks for a Linux x86-64 runner into /tmp/gitleaks: the version and the asset's sha256 come
# from .github/gitleaks.pin (the one pin ci.yml's secret-scan, secret-scan-nightly.yml and the pre-push hook read),
# and the archive is checked against that sha256 before it is unpacked. Run from the repository root.
set -euo pipefail

# The scans read a merge commit's own resolution with `--diff-merges=remerge` (git 2.36+). gitleaks passes on git's
# error, so an older git would scan less and stay green: it is refused here, before anything is downloaded.
git_version="$(git --version 2>&1)" || git_version="no git"
if [[ ! "$git_version" =~ ^git\ version\ ([0-9]+)\.([0-9]+) ]] \
    || (( BASH_REMATCH[1] < 2 || (BASH_REMATCH[1] == 2 && BASH_REMATCH[2] < 36) )); then
  echo "::error::the secret scan needs git 2.36 or newer (--diff-merges=remerge); this runner has: $git_version"
  exit 1
fi

pin=.github/gitleaks.pin
VERSION="$(sed -n 's/^VERSION=//p' "$pin")"
SHA256="$(sed -n 's/^SHA256_linux_x64=//p' "$pin")"
if [[ ! "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ || ! "$SHA256" =~ ^[0-9a-f]{64}$ ]]; then
  echo "::error::$pin names no usable VERSION and SHA256_linux_x64"
  exit 1
fi
curl -sSfL -o /tmp/gitleaks.tar.gz \
  "https://github.com/gitleaks/gitleaks/releases/download/v${VERSION}/gitleaks_${VERSION}_linux_x64.tar.gz"
echo "${SHA256}  /tmp/gitleaks.tar.gz" | sha256sum -c -
tar -C /tmp -xzf /tmp/gitleaks.tar.gz gitleaks
/tmp/gitleaks version
