---
id: D-20261215-scope-cuts-conditional
date: 2026-12-15
status: accepted
decided-by: owner
title: iPad mode, C4-10c and B12 become conditional
---

# iPad mode, C4-10c and B12 become conditional

## Context
C7-06 waited for the iPad mode (C7-03/C7-04), C7-01 for a second camera reader (C4-10c), and B12 (a Bluetooth design) has no consumer in the end product.

## Options
- All three conditional.
- Only the iPad deferred.
- Keep all three.

## Decision
Q7, owner: all three conditional. The iPad mode after the pilot only if a school asks; C4-10c only if a camera fails under OpenCV in session B or the pilot; B12 only if a radio need appears.

## Consequences
C7-06 no longer waits on C7-03/04; C7-01 no longer waits on C4-10c; B12 leaves the firmware line (P16).

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` and `QUESTIONS.md` (untracked), Q7.
