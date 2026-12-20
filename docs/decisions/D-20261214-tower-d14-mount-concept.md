---
id: D-20261214-tower-d14-mount-concept
date: 2026-12-14
status: accepted
decided-by: owner
title: Tower D14: the mount concept: four pins and four screws into embedded nuts
amends: D-20261214-tower-d12-base-located-by-pins
amended-by: D-20261214-tower-d15-printed-pins
---

# Tower D14: the mount concept: four pins and four screws into embedded nuts

## Context
D12 left the solution open; rounds 4–5 built cone studs that the coordinator's check rejected.

## Options
- Pins like the older `OHC_arm_base_5dof` / `OHC_arm_base_v2` plates plus screws into embedded nuts.
- Cone studs (rounds 4–5).

## Decision
Owner: four pins like the older plates (printed Ø5.0 × 5.2 mm at the four hole axes; the arm drops onto them with minimal play but not tight); four screws into four nuts embedded in the plate during a print pause, the nut pockets tight with no play; all base-side changes on the V1 base only, the owner adjusts the OMX base afterwards.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. Round 6 built it with steel dowels at new places (R, S, C1, C2); D15 switched to printed pins.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-14, after the round-1 CAD and my independent check `cad/VERIFY-COORDINATOR.md`)“.
