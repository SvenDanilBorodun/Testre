---
id: D-20261216-tower-d22-hex-floor-0-2-play
date: 2026-12-16
status: accepted
decided-by: owner
title: Tower D22: 0.2 mm play under the 3 mm hex nut
amends: D-20261216-tower-d21-3-mm-hex-nuts
amended-by: D-20261217-tower-d23-nut-holes-swapped
---

# Tower D22: 0.2 mm play under the 3 mm hex nut

## Context
The owner asked for 0.1 mm; 0.1 is not on the 0.2 mm layer grid (only 0 or 0.2).

## Options
- 0.2 mm (floor 2.2, pocket 3.2 high).
- 0 mm.

## Decision
Owner: „Give 0.1“, then chose „0.2 mm“: round 12d, the hex floor is 2.2, the pocket 3.2 high, a 3.0 nut has 0.2 free underneath; nuts up to 3.2 mm fit.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. D23–D25 changed the holes and moved the pocket; the 3.2 mm pocket stays.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), D22.
