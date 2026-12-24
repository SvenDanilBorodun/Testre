---
id: D-20261221-tower-2-41-14-screws-hand-tight
date: 2026-12-21
status: accepted
decided-by: owner
title: Tower 2.41.14: the four M5 screws of base B are only hand-tight, no quarter turn
amends: D-20261215-tower-d20-hex-nut-variant
---

# Tower 2.41.14: the four M5 screws of base B are only hand-tight, no quarter turn

## Context
The kit guide's tightening step came from the round-7 mount study (ISO 4032 nuts, „snug + a quarter turn“, up to 1.0 N·m). Plate 13b carries printed-in hex nuts, which D20 allows only at 0.5 N·m (worst-case safety 1.2); the verifier found the quarter turn unsafe for the hex-nut plate (m13: its roof fails near 0.8 N·m in the worst case), while each far screw needs only about 41 N of hold-down.

## Options
- Hand-tight with two fingers on the short leg of the 4 mm key, no quarter turn.
- Require a 0.5 N·m torque screwdriver.

## Decision
Owner: „Hand-tight, no quarter turn.“ Crosswise, two fingers on the short leg of the 4 mm key, stop as soon as the screw is firm; never the long leg as a lever; a torque screwdriver, if there is one, at 0.5 N·m, never more.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). `docs/TURM-KIT-AUFBAU.md` (kit list, step 3, production rules) and `tools/classroom_kit_README.md` say so, with the reason (the nuts tear out above about 0.8 N·m; each screw needs only about 41 N); no „Vierteldrehung“ and no 1.0 N·m remain. A coupon check with a torque gauge (verify m13) is the owner's. Amends D20's torque rule.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), `VERIFY-REPORT-2.41.14.md` m13, `cad/MOUNT-STUDY.md`, `cad/CAD-REPORT*.md`.
