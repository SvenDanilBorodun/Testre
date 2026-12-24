---
id: D-20261221-tower-2-41-14-guard-carries-tower-by-mat-slope
date: 2026-12-21
status: accepted
decided-by: owner
title: Tower 2.41.14: the tower guard turns the tower by the arm check's solved mat slope, like the arm
---

# Tower 2.41.14: the tower guard turns the tower by the arm check's solved mat slope, like the arm

## Context
The arm check solves the mat's slope and the calibrated arm model tilts the arm by it (`chain.tilt_rotation` about (base_axis_x, 0, `MAT_THICKNESS_M`)), but the guard placed the tower upright in the world: on a tilted mat the tower moved relative to the arm by up to about 9 mm over the constant at the gate's slope (verify finding M2; P-2's res_W up to 23.75 mm against a 14.5 mm residual).

## Options
- Fix it in 2.41.14: carry the tower by the same rotation (a Rule §2 behaviour change).
- Accept it and measure the solved slope on the first five kits, with a stop rule at |slope| > 0.25°.

## Decision
Owner (2026-12-21, as relayed by the conductor: „D-M2, mat tilt: fix it.“): the verify report's §5.4 fix. `fixture_guard.make_guard` turns every placed tower part by R_t about (base_axis_x, 0, `MAT_THICKNESS_M`) whenever the arm check gives `tilt`; both node sites pass the stored slopes, the simulator flat; the V1 driver has no slopes and stays uncalibrated.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). A flat mat is byte-identical to before; a malformed `tilt` gives a `RefusingGuard`. P-2's res_W equals res_A on every kit. The sign-off table of the implementation report carries the row; the owner signs it before the tag.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), `VERIFY-REPORT-2.41.14.md` M2 and §5.4, `IMPLEMENTATION-REPORT-2.41.13.md` §5 and §10.
