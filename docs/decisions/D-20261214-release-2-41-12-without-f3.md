---
id: D-20261214-release-2-41-12-without-f3
date: 2026-12-14
status: accepted
decided-by: owner
title: 2.41.12 is tagged without F3 and advertised before the hardware test
amends: D-20261213-release-2-41-12-path
---

# 2.41.12 is tagged without F3 and advertised before the hardware test

## Context
`D-20261213-release-2-41-12-path` made 2.41.12 = 2.41.11 + the stale-source fix, with F3 (the OMX
activation sync) to follow after trial A's rig check BC-1. On 2026-12-14 the 2.41.12 bump was merged
on `release/2.41` and BC-1 had not run.

## Options
- Wait for BC-1 and tag 2.41.12 with F3.
- Tag now without F3; F3 follows in a later release.

## Decision
Owner, 2026-12-14 10:36: "Tag now, no F3". `v2.41.12` was tagged on `release/2.41` without F3. Later the
same day, owner: "do w6 now so everything is fully released and can be tested": W6 advertised
2.41.12 before the hardware test.

## Consequences
The fleet moved from 2.41.9 to 2.41.12; the acceptance sheet became the hardware check of an
already-advertised release, and a failing row ships its fix as the next release. F3 ships after
BC-1 (still open). Rollback of the advertisement: re-run W6 with 2.41.9.

## Source
`STATE-2026-12-12.md` (untracked, the main checkout's plan folder), 2026-12-14 10:36 and 11:3x.
