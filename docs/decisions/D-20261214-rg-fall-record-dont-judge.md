---
id: D-20261214-rg-fall-record-dont-judge
date: 2026-12-14
status: accepted
decided-by: owner
title: RG-FALL records, and does not judge, a pose near the fall threshold
---

# RG-FALL records, and does not judge, a pose near the fall threshold

## Context
With the CAD masses the limp V1 arm still falls forward at HOME, but the gravity torque at some poses lies close to the fall threshold of 0.15 N·m, where the estimate cannot decide the fall direction.

## Options
- Judge every pose against 0.15 N·m.
- Record, without judging, poses within ±0.05 N·m of it.

## Decision
RG-FALL records a pose whose joint-2 torque lies within ±0.05 N·m of the 0.15 N·m threshold and does not judge it (`RECORD_BAND_NM = 0.05` and `fall_expectation()` in `native/bench/rg_h1_hold_home.py` on the masses branch).

## Consequences
Built on `feat/v1-cad-masses`, which merges only after the owner's C0 weighing.

## Source
`HANDOFF-2026-12-14.md` §5 (untracked, the main checkout's plan folder).
