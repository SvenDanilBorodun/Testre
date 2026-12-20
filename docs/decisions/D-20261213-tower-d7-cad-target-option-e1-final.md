---
id: D-20261213-tower-d7-cad-target-option-e1-final
date: 2026-12-13
status: accepted
decided-by: owner
title: Tower D7: the CAD target is only the Fusion document Option_E1_Final
---

# Tower D7: the CAD target is only the Fusion document Option_E1_Final

## Context
`OMXTower_v1` and `V1_5dof` were opened by mistake; the agent's 14 features in each were removed again and both proved identical to before.

## Options
- One document: `Option_E1_Final`.
- Edit every tower document.

## Decision
Owner: the CAD target is ONLY the Fusion document `Option_E1_Final` (V1 arm, `E1_Plate` = plate + merged foot with a rear hold-down extension x −224.5 … −172.2, 35.0 mm pockets, engraved ids next to them).

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. The parametric `Option_E1_Final` was later lost in a restart (D18); the final mount is STEP files (D28).

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-13)“.
