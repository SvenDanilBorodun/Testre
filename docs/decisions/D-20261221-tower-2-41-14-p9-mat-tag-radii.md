---
id: D-20261221-tower-2-41-14-p9-mat-tag-radii
date: 2026-12-21
status: accepted
decided-by: conductor
title: Tower 2.41.14: the V1 mat tags 404–406 sit at 0.371 / 0.367 / 0.365 m, not all at 0.365 m
amends: D-20261220-tower-d30-build-spec-accepted
---

# Tower 2.41.14: the V1 mat tags 404–406 sit at 0.371 / 0.367 / 0.365 m, not all at 0.365 m

## Context
D30 P9 moved the V1 mat's tags 404–406 nearer only if the field-tag proof failed; it did, and the build spec named one radius, 0.365 m. At 0.365 m tag 404's card reaches about 2 mm into the printed zone; the built radii keep each card 2 mm off it.

## Options
- 0.365 m for all three (the spec's letter).
- 0.371 / 0.367 / 0.365 m, each card clear of the zone.

## Decision
The implementer's deviation, accepted by the verifier (`VERIFY-REPORT-2.41.14.md` §5.3: needed) and carried into this record by the conductor on 2026-12-21; the radii are the implementer's design, not the owner's answer.

## Consequences
Lands with the tower release 2.41.14 on `release/2.41` and its `main` port (branches `feat/2.41.13-tower-real-lens` and `feat/tower-real-lens-port-main`, not yet merged when this was written). They are part of the fixture contract (`contract_hash` 533f01ad) and of the Rule §2 sign-off table the owner signs before the tag. Amends D30's P9.

## Source
`docs/plans/2026-12-13-tower-two-tags/` (untracked, the main checkout's plan folder), `IMPLEMENTATION-REPORT-2.41.13.md` §3 and §9.
