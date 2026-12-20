---
id: D-20261213-tower-d3-foot-changes
date: 2026-12-13
status: accepted
decided-by: owner
title: Tower D3: on the foot only the two pockets move and the hexagons they overlap are filled
amended-by: D-20261214-tower-d10-f2-trimmed-f1-deferred, D-20261214-tower-d17-honeycomb
---

# Tower D3: on the foot only the two pockets move and the hexagons they overlap are filled

## Context
D2 moves the two fixture-tag pockets on the foot of `E1_Plate`; the question was how much else of the foot may change.

## Options
- Move the pockets and fill the honeycomb hexagons they overlap.
- Redesign the foot.

## Decision
Owner: foot changes allowed: the two pockets move; honeycomb hexagons are filled. Nothing else (pad outline, chamfer, rib, socket, plate stay).

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. D10 later trimmed the rib (F2), D17 added a honeycomb on the plate.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-13)“.
