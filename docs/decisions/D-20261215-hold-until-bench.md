---
id: D-20261215-hold-until-bench
date: 2026-12-15
status: superseded
decided-by: owner
title: No agent work until the bench results are in
superseded-by: D-20261223-native-build-before-bench
amended-by: D-20261215-review-fixes-released, D-20261222-native-parts-without-bench-start
---

# No agent work until the bench results are in

## Context
Nothing native has touched hardware yet; building ahead of the bench risks rework (review finding E2E-03).

## Options
- A: build only hardware-independent work; hold merges that encode a pending measurement.
- Nothing until the bench results.

## Decision
Q1, owner: agents build hardware-dependent work only after the bench results ("that's why we did the stop"); follow-up: nothing until bench, the review fixes and native Stage 1 included.

## Consequences
Native Stage 1 (C4-07, C5-00, C4-08a/b) and everything after it waits for the bench results. Amended the same evening by `D-20261215-review-fixes-released`.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` and `QUESTIONS.md` (untracked), Q1.
