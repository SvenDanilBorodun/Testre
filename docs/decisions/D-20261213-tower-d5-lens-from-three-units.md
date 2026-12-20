---
id: D-20261213-tower-d5-lens-from-three-units
date: 2026-12-13
status: superseded
decided-by: owner
title: Tower D5: the contract lens is set from at least 3 measured U20CAM units
superseded-by: D-20261220-tower-d29-skip-lens-campaign
---

# Tower D5: the contract lens is set from at least 3 measured U20CAM units

## Context
The contract lens was never measured on a real unit before 2026-12-13; the rig had one camera.

## Options
- At least 3 measured units (a lens campaign, WP-L).
- The rig camera alone.

## Decision
Owner: the contract lens (`LENS_NOMINAL`, `LENS_BAND`) is set from ≥ 3 measured U20CAM units, not from the rig alone.

## Consequences
Superseded by D29 on 2026-12-20: the campaign is skipped and the lens comes from the rig camera's own measurement with a widened band. Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. Not in `main`'s code yet: `LENS_NOMINAL` f 1037.8, `LENS_BAND` f 965–1120.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-13)“.
