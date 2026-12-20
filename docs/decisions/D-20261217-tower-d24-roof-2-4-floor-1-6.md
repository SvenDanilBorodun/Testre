---
id: D-20261217-tower-d24-roof-2-4-floor-1-6
date: 2026-12-17
status: accepted
decided-by: owner
title: Tower D24: a thicker roof than floor over the hex nut (roof 2.4, floor 1.6)
amends: D-20261217-tower-d23-nut-holes-swapped
amended-by: D-20261217-tower-d25-roof-hole-5-6
---

# Tower D24: a thicker roof than floor over the hex nut (roof 2.4, floor 1.6)

## Context
The owner wanted the upper wall thicker than the lower one.

## Options
- Roof 2.4 / floor 1.6 (round 12f).
- Other splits.

## Decision
Owner: „So the upper wall is thicker than the lower wall“, then chose „Roof 2.4 / floor 1.6“: round 12f, the pocket moves 0.6 mm down, floor top 1.6, pause plane 4.8, pause before layer 25 / Z 5.0.

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. The M5 × 16 still catches ≥ 1.73 mm of thread; the kit's nut pause is layer 25.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), D24.
