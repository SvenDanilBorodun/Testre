---
id: D-20261215-ci-changes-approved
date: 2026-12-15
status: accepted
decided-by: owner
title: Three CI changes approved: firmware build, PR-range secret scan, canary call
amended-by: D-20261215-p19b-installer-split
---

# Three CI changes approved: firmware build, PR-range secret scan, canary call

## Context
No CI job compiles the ESP-IDF firmware; a false positive on any branch failed every PR's full-history secret scan; the weekly canary copied the jobs it watches.

## Options
- All three.
- Only the firmware build and the canary.
- None.

## Decision
Q8, owner: all three. The real ESP-IDF firmware build in CI (twice, equal hashes, no signing key; OWNER-FW-CI = yes); the PR secret scan over the PR's own commits only (`main` and a nightly keep the full history); „The weekly canary calls the installer workflow instead of copying it“ (option (3) as asked).

## Consequences
P18a, P18b and P19 are approved, the P18b narrowing of the PR-time scan included. Option (3) names
the installer workflow; its call is `D-20261215-p19b-installer-split`. P19's other half, the canary
calling `native-proof.yml`, is not part of this answer: it is a spec item released with the whole
spec (`D-20261215-review-fixes-released`).

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` and `QUESTIONS.md` (untracked), Q8.
