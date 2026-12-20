---
id: D-20261214-tower-d8-e1-plate-both-arms
date: 2026-12-14
status: accepted
decided-by: owner
title: Tower D8: E1_Plate is the foot for both arms
amended-by: D-20261214-tower-d13-location-v1-only
---

# Tower D8: E1_Plate is the foot for both arms

## Context
One plate design for the V1 and the OMX keeps one kit print set and one fixture contract.

## Options
- `E1_Plate` for both arms.
- A second plate for the OMX.

## Decision
Owner: `E1_Plate` is the foot for BOTH arms (V1 and OMX). The CAD agent checks that an OMX base mounts on it with its joint-1 axis on F (0, 0); if not, it reports the options and designs nothing.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. D13 later limits the pin location to the V1; the owner designs a new OMX base on the documented interface.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-14, after the round-1 CAD and my independent check `cad/VERIFY-COORDINATOR.md`)“.
