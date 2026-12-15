---
id: D-20261215-leader-pruefen-in-c5-02
date: 2026-12-15
status: accepted
decided-by: conductor
title: „Leader prüfen“ is built in C5-02
---

# „Leader prüfen“ is built in C5-02

## Context
The owner decided on 2026-12-12 (`LEADER-DESIGN-O4.md` Q3, §6.6): no calibration step for students, a read-only
„Leader prüfen“ instead. No package of spec C's index built it (E2E-20).

## Options
- A package of its own.
- In C5-02, which makes teleop a state and already shows the leader's limp check.

## Decision
The architect's design (the review spec's P16 item 4), which the owner released together with the
whole spec ("give an extreme precise agent the task to do all fixes from the spec",
`D-20261215-review-fixes-released`) without deciding it item by item: C5-02's scope gains „Leader prüfen“: with the leader in its printed holder, PREPARE's reads (no motion, nothing
written), the mapped pose against HOME at 0.05 rad per joint, B11's provisioning record as data, §6.6's three German
sentences.

## Consequences
C5-02's index row and appendix 5 entry name it; nothing else moves.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/SPEC.md` P16 item 4 (untracked); VERIFY E2E-20.
