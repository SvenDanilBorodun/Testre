"""Remaining check findings in Appendices 5, 6, 3 (test names, the C4-13 dependency, the budget chain)."""
import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
a = Doc('SPEC-C-appendix-wp-phase4-5.md')
a.rep("""- **acceptance** (1) Before `/edubotics/activate` the link sees `connect`, heartbeats and the boot
  energise and nothing else; `connect` is seen BEFORE the node module is imported""",
"""- **acceptance** (1) `test_activation_bridge.py::test_nothing_is_sent_before_activate`: before
  `/edubotics/activate` the link sees `connect`, heartbeats and the boot
  energise and nothing else — and `::test_no_setting_starts_a_motion_at_start`: that holds for every
  key of `settings.json`, of `kit.json` and of the policy, and for every `EDUBOTICS_*` name
  (`EDUBOTICS_REQUIRE_ACTIVATION=0` among them), each varied in turn; `connect` is seen BEFORE the
  node module is imported""")
a.rep("""  dropped or reordered. (4) During inference each message is exactly one `setpoint`; a 15 s gap""",
"""  dropped or reordered. (4) During inference each message is exactly one `setpoint`
  (`test_arm_bridge_rail.py::test_one_point_is_one_setpoint`); a 15 s gap""")
a.save()

b = Doc('SPEC-C-appendix-wp-phase6-7.md')
b.rep("""C4-08b), the collision recovery's engine half is C5-03, the orderly end is C5-04. The V1 pictures
  (C5-09) are a named release condition, not a dependency.""",
"""C4-08b), the collision recovery's engine half is C5-03, the orderly end is C5-04. C4-13 is a
  dependency since the independent check of revision 4: it creates `docs/NATIVE-SCHOOL-PC.md`, the
  per-PC sheet this package writes owner R10's pre-install record into. The V1 pictures
  (C5-09) are a named release condition, not a dependency.""")
b.save()

c = Doc('SPEC-C-appendix-invariants.md')
c.rep("`test_activation_bridge.py::test_no_setting_starts_a_motion_at_start` (every key of `settings.json` and the policy key varied: the link sees no `traj`) |",
      "`test_activation_bridge.py::test_no_setting_starts_a_motion_at_start` (every key of `settings.json`, of `kit.json` and of the policy varied, and every `EDUBOTICS_*` name: the link sees no `traj`; C4-09 acceptance 1) |")
c.rep("Budgets: node 30 s < robot-tier kill 40 s < station stop 120 s. A Windows session end has no such time:",
      "Budgets, four named constants held in order by `test_stop_budget.py` (C4-08a): node 30 s < `ROBOT_TIER_STOP_BUDGET_S` 40 s < `STATION_STOP_BUDGET_S` 120 s < `STATION_PARENT_GONE_BUDGET_S` 130 s. A Windows session end has no such time:")
c.rep("| C4-05, C5-08, C4-12 |", "| C4-05, C4-08a, C5-08, C4-12 |")
c.rep("| §2 new, owner-decided on 2026-11-28: the HAT's BOOT key stops and holds (R4); torque off after 5 minutes without a heartbeat (R5); a board that restarts holding a torqued arm latches (`RESTART_HOLD`) | new ⚠ | all three are the BOARD's (spec B). The engine only shows them and never clears a latch outside a student's activation; after the 5-minute torque-off it does not energise by itself |",
      "| §2 new, owner-decided on 2026-11-28: the HAT's BOOT key stops and holds (R4); torque off after 5 minutes without a heartbeat (R5); a board that restarts holding a torqued arm latches (`RESTART_HOLD`) | new ⚠ | all three are the BOARD's (spec B). The engine only shows them and never clears a latch outside a student's activation; after the 5-minute torque-off it does not energise by itself. Spec B's general rule (final): EVERY latch set in TELEOP or SETPOINT ends that mode — so teleop reads `LOST` with that code, and a Cloud-Inferenz run is ENDED once with that code's sentence (the same one-shot as for `setpoint_lost`) |")
c.rep("| §2 Cloud-Inferenz drives the arm on the same rail and adds nothing | K |", "| §2 Cloud-Inferenz drives the arm on the same rail and adds nothing (one end rule joins, owner-confirmed 2026-11-25 for `setpoint_lost` and generalised in revision 4 to every latch the board sets in SETPOINT; main file §7) | K |")
c.save()
