#!/usr/bin/env bash
# Replays release.yml::version-preflight's four-site check for a given tag.
# Usage: probe_version_preflight.sh <repo-root> <tag-version>
set -u
cd "$1"; TAG_VERSION="$2"
FILE_VERSION="$(tr -d '[:space:]' < VERSION)"
fail=0
[ "$TAG_VERSION" = "$FILE_VERSION" ] || { echo "FAIL tag v$TAG_VERSION != VERSION $FILE_VERSION"; fail=1; }
ISS="$(grep -E '^AppVersion=' robotis_ai_setup/installer/robotis_ai_setup.iss | head -1 | cut -d= -f2 | tr -d '[:space:]')"
GUI="$(grep -oE 'return "[0-9]+\.[0-9]+\.[0-9]+"' robotis_ai_setup/gui/app/constants.py | head -1 | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' || true)"
PI="$(grep -oE 'return "[0-9]+\.[0-9]+\.[0-9]+"' robotis_ai_setup/pi_agent/constants.py | head -1 | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' || true)"
for pair in "iss:$ISS" "gui:$GUI" "pi:$PI"; do
  [ "${pair#*:}" = "$FILE_VERSION" ] || { echo "FAIL ${pair%%:*} literal ${pair#*:} != VERSION $FILE_VERSION"; fail=1; }
done
echo "VERSION=$FILE_VERSION iss=$ISS gui=$GUI pi=$PI"
[ "$fail" = 0 ] && echo PASS || echo FAILED
exit $fail
