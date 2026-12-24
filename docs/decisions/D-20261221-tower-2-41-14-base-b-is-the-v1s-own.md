---
id: D-20261221-tower-2-41-14-base-b-is-the-v1s-own
date: 2026-12-21
status: accepted
decided-by: owner
title: Tower 2.41.14: base B is the V1's own base; every kit ships new, the guide describes the first assembly only
amends: D-20261220-tower-d28-final-mount
---

# Tower 2.41.14: base B is the V1's own base; every kit ships new, the guide describes the first assembly only

## Context
D28 made plate 13b with base B the final mount. The kit guide asked how a school moves its V1 from the old foot onto base B and how the V1 is fastened to base B.

## Options
- A migration from the old foot in the guide.
- First assembly only, the V1 built on base B before the kit ships.

## Decision
Owner (2026-12-21, as relayed by the conductor): no tower kit has shipped, so no school has an old-foot kit; every kit ships new with plate 13b and base B, and the guide describes the first assembly only. Base B is the V1's own base: the arm is built on it before the kit ships, and teachers never separate them.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). The guide's kit list, step 3 and production rules say so; the open questions are gone from KNOWN-ISSUES and the implementation report. Old-foot wording stays only for the owner's own rig or a print-shop mistake. Amends D28.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), `IMPLEMENTATION-REPORT-2.41.13.md` §7 and §10; the conductor's messages of 2026-12-21.
