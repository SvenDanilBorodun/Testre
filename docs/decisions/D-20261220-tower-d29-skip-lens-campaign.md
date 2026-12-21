---
id: D-20261220-tower-d29-skip-lens-campaign
date: 2026-12-20
status: accepted
decided-by: owner
title: Tower D29: the lens campaign is skipped; the contract lens comes from the rig camera
supersedes: D-20261213-tower-d5-lens-from-three-units
amended-by: D-20261220-tower-d30-build-spec-accepted
---

# Tower D29: the lens campaign is skipped; the contract lens comes from the rig camera

## Context
D5 asked for at least 3 measured U20CAM units. The rig camera's own calibrations arrived on 2026-12-20 (R1, stock 2.41.9 checks: f 1231.5; R5, a loosened photo limit: f 1270.5; principal point 42–47 px right of centre; aspect 0.7–1.05 % off; k1 −0.13…−0.15). The rig patches were workarounds and are not adopted.

## Options
- Run the campaign of at least 3 cameras (D5).
- Take the rig camera's measurement and widen the band around it.

## Decision
Owner: „Let's skip the bench test.“ The contract lens comes from the rig camera's own measurement; the band is widened around it (about ±8 % in f), and the owner signs both. The view gate runs over that band. Not decided: measuring every kit camera during production (offered).

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. Not in `main`'s code yet: `LENS_NOMINAL` f 1037.8, `LENS_BAND` f 965–1120. The gate of D29 (`GATE-D29-RESULT.md`, the conductor's): the rig camera passes with room, the proposed f 1150–1350 fails at its long end; recommended f 1150–1300, centre ±60 across / ±30 vertical, aspect ±1.5 %, window x0 280, a per-camera production check, awaiting the owner's signature (the lens band is ask-first).

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), D29 and „Gate of D29“, and `GATE-D29-RESULT.md` beside it.
