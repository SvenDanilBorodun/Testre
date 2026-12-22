---
id: D-20261214-tower-d13-location-v1-only
date: 2026-12-14
status: accepted
decided-by: owner
title: Tower D13: the pin location is designed for the V1 arm only
amends: D-20261214-tower-d8-e1-plate-both-arms
amended-by: D-20261221-tower-2-41-14-omx-base-deferred, D-20261222-omx-kits-first
---

# Tower D13: the pin location is designed for the V1 arm only

## Context
The owner designs a new OMX base anyway. Round 4 built four cone studs; the coordinator's check found the cone height uncontrolled, the seating force underestimated and the 0.30 mm nest redundant.

## Options
- V1 only, the interface documented for the new OMX base.
- Both arms now.

## Decision
Owner: the D12 location is designed for the V1 arm only. The plate's base interface (hole pattern, hole size, bottom face, any locating feature) is documented in `cad/PIN-STUDY.md` so the new OMX base can adopt it. Modifying the V1 base part stays an owner decision.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. OMX kits wait for the owner's new OMX base; V1 kits can ship first.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-14, after the round-1 CAD and my independent check `cad/VERIFY-COORDINATOR.md`)“.
