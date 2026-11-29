"""Independent-check findings and the final seam terms in Appendix 6."""
import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
b = Doc('SPEC-C-appendix-wp-phase6-7.md')

# C7-02: firmware precondition (seam change 2)
b.rep("""new build itself. The station asks for both confirmations, runs the orderly end and calls
  `torque_off()` first (the board updates only limp or idle). The surface is RC-14:""",
"""new build itself. The station asks for both confirmations, runs the orderly end and calls
  `torque_off()` first: the board accepts an update only with torque mask 0, in every state — a held
  arm, an idle HOLD included, is refused `dfu_state` (spec B's final rule) —, so the station starts
  the call only after its own `torque_off()` answered and never „because the arm is only holding".
  The surface is RC-14:""")
b.rep("""the call runs outside the request timeout and its progress is readable by job id; a `dfu_rejected`
  answer is shown with spec B's sentence.""",
"""the call runs outside the request timeout and its progress is readable by job id; a `dfu_rejected`
  answer and a `dfu_state` answer (the fake board still holds a servo) are each shown with spec B's
  sentence, and no update is started with a torque mask other than 0.""")

# C7-01: PILOT-FW-1, the IT sheet, the label, dependsOn C4-13
b.rep("""  `B-S8`, `B-SJ`, `B-FIRMWARE-ARTIFACT` (the first `--channel pilot` image and its
  `SIGNED-MANIFEST.json`), `OWNER-FW-CI`""",
"""  `B-S8`, `B-SJ`, `B-FIRMWARE-ARTIFACT` (the first `--channel pilot` image and its
  `SIGNED-MANIFEST.json` — in spec B's final plan that is its release gate `PILOT-FW-1`, after B18
  and `OWNER-FW-CI`; until then a kit is set up with spec B's reproducible `prod` build flashed by
  esptool, and this package embeds nothing), `OWNER-FW-CI`""")
b.rep("- **dependsOn** C4-12, C5-03, C5-04, C5-07, C5-08, C6-04\n",
      "- **dependsOn** C4-12, C4-13, C5-03, C5-04, C5-07, C5-08, C6-04\n")
b.rep("""  read by the reviewer's agent). So: (1) the pilot rule is written into the IT sheet and
  `docs/NATIVE-SCHOOL-PC.md` — Smart App Control off or in evaluation;""",
"""  read by the reviewer's agent). So: (1) the pilot rule is written into
  `docs/NATIVE-SCHOOL-PC.md` (created by C4-13, a dependency of this package; C7-03's IT sheet
  repeats the rule, acceptance 12 there) — Smart App Control off or in evaluation;""")
b.rep("`msvcp140.dll` and the torch wheel bundles none (CONFIRMED by round 1 on the zip and the wheel's\n  listing);",
      "`msvcp140.dll` and the torch wheel bundles none (PLAUSIBLE: observed by the round-1 reviewer on the\n  zip and the wheel's listing, not by me);")

# C6-02: files it must edit
b.rep("""  `SRV/test/test_robot_api_generated.py`, `RAS/tests/test_code_runner_limits_lockstep.py`,
  `native/tests/platform_skips.json`""",
"""  `SRV/test/test_robot_api_generated.py`, `RAS/tests/test_code_runner_limits_lockstep.py`,
  `native/tests/platform_skips.json`, `native/engine/edubotics_station/robot_env.py` (the ONE
  computed name that hands the package SID to the robot tier, with its `test_robot_env.py` row),
  `native/tests/characterisation/t08_*`""")

# C7-03: the VLAN check in the acceptance
b.rep("""  Intelligent Tracking Prevention, ITP, clears script-writable storage then — PLAUSIBLE, WebKit), and the wording of `piAuth.js`'s two texts that
  say „Pi".""",
"""  Intelligent Tracking Prevention, ITP, clears script-writable storage then — PLAUSIBLE, WebKit), and the wording of `piAuth.js`'s two texts that
  say „Pi". (14) `SCHOOL-LAN`, on the school's network: from a device in ANOTHER subnet or VLAN the
  lan port does not answer (the firewall rule's `LocalSubnet` scope) while an iPad in the PC's subnet
  pairs and works; both observations are rows of the checklist document.""")
b.save()

c = Doc('SPEC-C-appendix-compat-runtime.md')
c.rep("""(recorded by `native/tests/differential/record_reference.sh`, re-checked by the job
`compat-differential`), and (b)""",
"""(recorded by `native/tests/differential/record_reference.sh`, re-checked by
`native/tests/test_reference_drift.py`, A6), and (b)""")
c.rep("(React uses both spellings, CONFIRMED by round 1)", "(React uses both spellings: 22 and 19 occurrences in `MGR/src`, CONFIRMED, main file P52)")
c.save()
