#!/usr/bin/env bash
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
#
# Records every reference fixture of native/tests/fixtures/rclpy_reference/ from real rclpy in the reference
# image of spec C, Appendix 1 A6 (spec C, C4-04): the image named by digest in REFERENCE_IMAGE, which must be
# local (nothing here pulls), and committed code only (each recorder refuses a tree that differs from its commit
# outside native/tests/fixtures/). Two recorders, one image:
#
#   recorder.py                          the runtime's scenarios (scenarios/*.py but r20) and rclpy_api.json
#   r20_message_field_types.py --record  C4-03's message classes (r20)
#
#   bash native/tests/differential/record_reference.sh
#
# Then run native/tests (test_differential.py, test_idl.py, test_vendored_scheduler.py) and commit the fixtures.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python="${PYTHON:-python3}"
image="$(tr -d '[:space:]' < "$here/REFERENCE_IMAGE")"
case "$image" in
  ghcr.io/svendanilborodun/physical-ai-server@sha256:*) ;;
  *) echo "record_reference.sh: REFERENCE_IMAGE must name the image by digest, not '$image'" >&2; exit 1 ;;
esac

"$python" "$here/recorder.py"
"$python" "$here/scenarios/r20_message_field_types.py" --record "$image"
echo "recorded from $image"
