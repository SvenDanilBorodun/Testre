---
id: D-20261215-p19b-installer-split
date: 2026-12-15
status: accepted
decided-by: owner
title: Split the installer workflow so the read-only canary can call its build
amends: D-20261215-ci-changes-approved
amended-by: D-20261220-p19b-port-before-2-41-13
---

# Split the installer workflow so the read-only canary can call its build

## Context
Q8's option (3), approved: „The weekly canary calls the installer workflow instead of copying it“.
`release-installer.yml`'s
installer job asks for `contents: write`, and GitHub refuses at start-up a call whose caller grants
less, so the read-only canary cannot call it as it is (P19's installer half was not built).

## Options
- Give the canary's calling job `contents: write` (against the canary's read-only rule).
- Split `release-installer.yml`: a read-only reusable build, and a separate publish job.
- Keep the canary's hand copies of the installer jobs.

## Decision
Owner, 2026-12-15 night (after asking for an explanation): split `release-installer.yml`. Its
installer build becomes a read-only reusable workflow; the release workflow calls it and publishes in
a separate job with `contents: write`; the canary calls only the read-only build. This answer is the
OK for this release-workflow edit.

## Consequences
Queued as package P19b. The canary's two hand copies of the installer jobs stay until P19b merges.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked), „2026-12-15 night".
