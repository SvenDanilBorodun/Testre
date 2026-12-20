---
id: D-20261214-tower-d11-arm-can-hide-481
date: 2026-12-14
status: accepted
decided-by: conductor
title: Tower D11: the V1 arm may hide the moved tag 481 in a few zone poses
---

# Tower D11: the V1 arm may hide the moved tag 481 in a few zone poses

## Context
The coordinator's check of the E1 edit (`cad/VERIFY-COORDINATOR.md`, 2026-12-14): the V1 arm can hide the new 481 in 31 of 1440 zone poses (35 mm link radius; 12 at 25 mm), all at the innermost radius on the right; never in the arm-check poses, HOME or the observation pose.

## Options
- Accept the residual and name the arm in the refusal text.
- Move the tags again.

## Decision
Conductor (a residual the coordinator accepted, not an owner answer): accepted; the tower work (WP-R) also adds the arm to `FIXTURE_HIDDEN_DE` (lockstep with the page), for example „… Bitte nichts darauf abstellen und den Arm in die Grundstellung fahren.“

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. Not in `main`'s code yet: `autocal/texts_de.py::FIXTURE_HIDDEN_DE` does not name the arm.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „D11 (mine, residual)“, and `cad/VERIFY-COORDINATOR.md` beside it.
