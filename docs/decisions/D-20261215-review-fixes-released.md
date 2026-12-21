---
id: D-20261215-review-fixes-released
date: 2026-12-15
status: accepted
decided-by: owner
title: The end-to-end review fixes run now; native Stage 1 stays held
amends: D-20261215-hold-until-bench, D-20261214-c4-05d-clamp-now
---

# The end-to-end review fixes run now; native Stage 1 stays held

## Context
The hold of `D-20261215-hold-until-bench` covered the review-fix packages too.

## Options
- Keep everything held.
- Release the review fixes.

## Decision
Owner: "give an extreme precise agent the task to do all fixes from the spec". In scope: P1, P2, P3, P8, P9 (2.41.13 without the private default), P11, P14a, P16, P18a, P18b, P19, P21, P20. Still held: P17 (needs C4-07), P14b (after the pinch-force measurement), P15 (a verification), P12/P13 (the legal entity), native Stage 1.

## Consequences
P21's merge deploys an irreversible deletion path and is asked before merging. P9 carries the C4-05d
port into 2.41.13 without F3, so it no longer waits for the F3 release (`D-20261214-c4-05d-clamp-now`).

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` and `QUESTIONS.md` (untracked), the update of 2026-12-15.
