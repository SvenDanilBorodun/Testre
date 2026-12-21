---
id: D-20261221-p21-merge-after-final-verification
date: 2026-12-21
status: accepted
decided-by: owner
title: P21 may be merged (W2 deploys it) once the final verifier says safe to deploy with nothing open
amends: D-20261215-erasure-reaches-hf-datasets
---

# P21 may be merged (W2 deploys it) once the final verifier says safe to deploy with nothing open

## Context
P21 (the confirmed deletion erases what EduBotics recorded in the student's own Hugging Face account) deploys an irreversible deletion path with its merge: a push to `main` runs W2. Its merge was asked first (`D-20261215-erasure-reaches-hf-datasets`). The conductor asked for the go (question 3).

## Options
- (a) Merge as soon as the final verifier says „safe to deploy“ with nothing open.
- (b) Merge only after another owner review.

## Decision
Owner: „1B 2a 3a, 4a." Question 3 = (a).

## Consequences
The conductor merges P21 when the final verification of the main chain says „safe to deploy“ and nothing is open against it; W2 then deploys it. RV2D-16 (a pre-existing NIT, deferred with its trigger) is not „open“ in this sense (the final verifier accepted the deferral).

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked, the main checkout's plan folder), „2026-12-21, answers to the conductor's four open questions“.
