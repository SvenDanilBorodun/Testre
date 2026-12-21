---
id: D-20261220-p15-sag-growth-rule
date: 2026-12-20
status: accepted
decided-by: owner
title: The bench hold tool's sag stop rule fires on the sag's growth during the hold
amends: D-20261220-p15-bench-tool-answers
---

# The bench hold tool's sag stop rule fires on the sag's growth during the hold

## Context
Q2 of `D-20261220-p15-bench-tool-answers` took the design droop envelope as an absolute stop line, on the premise that it is the droop the tower guards allow for. The re-verifier (`VERIFY-RV-P15.md`, Q-RV1) showed it is not: the guard allows about (0.022, 0.064, 0.045) rad at HOME, the rule compares the servo's own encoder error, and only the bench shows whether HOME's own gravity torque on joint 4 already crosses the envelope at a hold's first sample.

## Options
- (a) Keep the envelope as an absolute stop line; a first-sample warning ends that run.
- (b) Stop when the sag grows during the hold beyond a bound, and record the first settled reading as C1b's measured sag (recommended).

## Decision
Owner: „yes, both recommended“ (the same answer took OQ-RV2-1 = (a), the erasure work's upload registration): (b). The stop rule fires when the sag GROWS during the hold beyond a bound (one named constant); the first settled reading is recorded as C1b's measured sag. It replaces Q2's absolute design envelope.

## Consequences
Built on `fix/p15-bench-hold-tool` (its own builder). The envelope stays a recorded reference, not a stop line. Reopened by the bench's measured sag at 0/20/50/100 g.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked, the main checkout's plan folder), „2026-12-20, late“, and `VERIFY-RV-P15.md` §8.
