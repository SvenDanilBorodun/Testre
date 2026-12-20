---
id: D-20261217-tower-d23-nut-holes-swapped
date: 2026-12-17
status: accepted
decided-by: owner
title: Tower D23: the nut pocket's roof and floor holes are swapped
amends: D-20261216-tower-d22-hex-floor-0-2-play
amended-by: D-20261217-tower-d24-roof-2-4-floor-1-6
---

# Tower D23: the nut pocket's roof and floor holes are swapped

## Context
The hex pocket had a smaller roof hole and a larger floor hole.

## Options
- Swap them (round 12e).
- Keep them.

## Decision
Owner: „the hole made on the bottom make it the upper hole, and the hole on the upper side make it the bottom hole“: round 12e, roof hole Ø6.00 plain, floor hole Ø5.20 with a 0.3 × 45° chamfer at the bed face.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. D25 later made the roof hole Ø5.6.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), D23.
