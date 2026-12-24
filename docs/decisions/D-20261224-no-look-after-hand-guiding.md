---
id: D-20261224-no-look-after-hand-guiding
date: 2026-12-24
status: accepted
decided-by: owner
title: The joints are looked at before the first torque-on of a start, not again after hand guiding
supersedes:
superseded-by:
amends:
amended-by:
---

# The joints are looked at before the first torque-on of a start, not again after hand guiding

## Context
A joint of the V1 that was turned by hand more than about 3.6 degrees past the end of its position map is driven the long way round, almost half a turn, when its servo is switched on. Today's driver (`feetech_arm_node.py`) looks at every joint before the first torque-on of a start (`probe_bus`, `BOOT_POSITION_TOLERANCE_TICKS`) and refuses. It does not look again when a student has made the arm limp, guided it by hand and switches it on again. The check of package C4-09 found that the native app had lost the first look; it comes back as today's (no question). The second look would be a new stop, so it was the owner's to decide (Rule §2). Whether a real V1's joint can be turned that far is unknown until the bench.

The question as it was put to the owner: „Should the app check all joints every time the arm is switched on again after hand guiding? A: yes (my advice), B: as today, only after a start.“

## Options
- A: the same look before every torque-on: the arm stays limp and the app says which joint to turn back.
- B: as today.

## Decision
Owner, 2026-12-24: „1b“, that is B.

## Consequences
- The native app looks exactly where today's product looks: before the first torque-on of a start. The board's own part (B11) must not look at more occasions than that either.
- The risk stays as it is today, in both products, and stands in `docs/KNOWN-ISSUES.md`.
- The bench shows how far each joint of a real V1 can be turned past its range. Reopened by: a joint that gets there by hand, or an arm that did it.
