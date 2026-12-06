#!/usr/bin/env bash
# Probe (spec C revision 7, owner answers 2026-12-06, OQ-C6): REST_POSE placed BELOW the fixture contract block, like
# 2.41.4's HANDHELD_BOARD. Copies the four paths test_scene_fixture.py reads into a scratch tree (never edits the
# checkout), adds a placeholder REST_POSE after HANDHELD_BOARD, runs test_scene_fixture.py unedited and prints
# contract_hash() and whether REST_POSE reached CONTRACT_NAMES / contract_values(). The value is a placeholder: the
# real one is the owner's (OWNER-SIGNOFF-REST-POSE).
# Usage: probe_rest_pose_below_block.sh <repo root> <scratch dir>
set -euo pipefail
ROOT=$1; S=$2
rm -rf "$S"; mkdir -p "$S"
(cd "$ROOT" && rsync -a --relative physical_ai_tools/physical_ai_server/physical_ai_server physical_ai_tools/physical_ai_server/test \
  tools/export_scene_fixture.py physical_ai_tools/physical_ai_manager/src/components/Workshop/fixture "$S"/)
python3 - "$S" <<'PY'
import sys
p = sys.argv[1] + '/physical_ai_tools/physical_ai_server/physical_ai_server/workflow/scene_fixture.py'
s = open(p).read()
anchor = '    "page_mm": (297.0, 210.0),   # A4 landscape: (width, height)\n}\n'
assert s.count(anchor) == 1
s = s.replace(anchor, anchor + "\n\n# the rest pose (probe): NOT part of the contract block, not in CONTRACT_NAMES\n"
                                "REST_POSE = {'v1': (0.0, 0.64, 0.64, 0.0, 0.0)}\n")
open(p, 'w').write(s)
PY
cd "$S/physical_ai_tools/physical_ai_server"
python3 -m pytest -q -p no:cacheprovider test/test_scene_fixture.py | tail -1
python3 -c "
import sys; sys.path.insert(0, '.')
from physical_ai_server.workflow import scene_fixture as sf
print('contract_hash', sf.contract_hash()[:16], 'in CONTRACT_NAMES', 'REST_POSE' in sf.CONTRACT_NAMES,
      'in contract_values', 'REST_POSE' in sf.contract_values())"
