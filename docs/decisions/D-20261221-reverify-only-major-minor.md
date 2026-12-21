---
id: D-20261221-reverify-only-major-minor
date: 2026-12-21
status: accepted
decided-by: owner
title: Only MAJOR/MINOR fixes and fixes touching the arm, student data or a release go back to a verifier
amends: D-20261213-verifier-grouping
---

# Only MAJOR/MINOR fixes and fixes touching the arm, student data or a release go back to a verifier

## Context
Every fix round sent every finding back to a zero-trust verifier, NIT-only fixes (a comment, a docstring, a wording) included. The conductor asked whether that stays (question 2).

## Options
- (a) Only MAJOR/MINOR fixes and anything touching the arm, student data or the release go back to a verifier; NIT-only fixes the conductor checks himself.
- (b) Every fix goes back to a verifier.

## Decision
Owner: „1B 2a 3a, 4a." Question 2 = (a).

## Consequences
A fix round's NIT-only fixes are checked by the conductor; a NIT inside an arm, student-data or release path still goes to a verifier.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked, the main checkout's plan folder), „2026-12-21, answers to the conductor's four open questions“.
