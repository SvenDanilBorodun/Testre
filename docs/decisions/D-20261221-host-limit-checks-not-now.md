---
id: D-20261221-host-limit-checks-not-now
date: 2026-12-21
status: accepted
decided-by: owner
title: Session B gets no host disk or RAM check now; the two loose limits stay named in KNOWN-ISSUES
---

# Session B gets no host disk or RAM check now; the two loose limits stay named in KNOWN-ISSUES

## Context
The limits audit of 2026-12-20 (`LIMITS-AUDIT.md`, its TOO LOOSE items 1 and 2) found that the recording disk floors (`signal_status.py::DISK_START_FLOOR_BYTES` 3 GB, `DISK_CRITICAL_FLOOR_BYTES` 1 GB) probably read the WSL2 virtual disk, not C:, and that nothing checks the host's RAM while `.wslconfig` gives the VM 8 GB and the containers' memory limits add up to 9.3 GB. The conductor asked whether session B on a school PC gets these checks (question 1).

## Options
- (a) Session B measures both (a `df` next to C:'s free space; peak `docker stats` on an 8 GB and a 16 GB PC).
- (b) Not now: both stay named in KNOWN-ISSUES with their triggers.

## Decision
Owner: „1B 2a 3a, 4a." Question 1 = (b): session B does not get the disk-floor and host-RAM checks now.

## Consequences
`docs/KNOWN-ISSUES.md` names both findings with their triggers (a school reports C: full or memory pressure, or the owner schedules the check). No code changes.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/OWNER-ANSWERS.md` (untracked, the main checkout's plan folder), „2026-12-21, answers to the conductor's four open questions“, and `LIMITS-AUDIT.md` beside it.
