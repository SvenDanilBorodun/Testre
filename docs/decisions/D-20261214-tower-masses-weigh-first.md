---
id: D-20261214-tower-masses-weigh-first
date: 2026-12-14
status: accepted
decided-by: owner
title: Tower guard masses: weigh the V1 first, then decide
---

# Tower guard masses: weigh the V1 first, then decide

## Context
The V1's URDF masses are about 2.2× too heavy (servos at steel density); the CAD estimate differs, and the masses probe showed neither set is conservative at every pose (no driver verdict changes).

## Options
- B: keep the hand estimates and re-derive with tower-two-tags.
- Correct the masses right after the weighing.

## Decision
Deferred: the owner weighs the real V1 first (bench C0), then decides between B and correcting. Until then the code keeps the hand estimates (B by default).

## Consequences
Raised again when the C0 readings arrive.

## Source
`HANDOFF-2026-12-14.md` §5 (untracked, the main checkout's plan folder) (2026-12-14 late).
