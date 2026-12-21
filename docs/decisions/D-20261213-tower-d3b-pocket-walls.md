---
id: D-20261213-tower-d3b-pocket-walls
date: 2026-12-13
status: accepted
decided-by: owner
title: Tower D3b: at least 1.0 mm of solid pad top around each pocket
amended-by: D-20261214-tower-d9-pockets-35-00
---

# Tower D3b: at least 1.0 mm of solid pad top around each pocket

## Context
The moved pockets (D2) sit close to the pad outline, the rib and each other.

## Options
- A 1.0 mm minimum wall.
- The older 2.0 mm rule (gives the same hexagon fill set, `cad/CAD-REPORT.md`).

## Decision
Owner: at least 1.0 mm of solid pad top between each pocket and the pad outline, the rib/socket, any remaining hole and the other pocket (plan: 481 → edge 1.35, rib 1.09; 480 → chamfer 1.05; pocket gap 1.20).

## Consequences
Lands with the tower release on `release/2.41`, planned 2.41.14 after the review fixes' 2.41.13, then its `main` PR. The CAD itself lives outside the repository (the owner's Fusion documents and STEP files); the repository's part (the kit guide's and `docs/TURM-KIT-AUFBAU.md`'s production rules) is not in `main` yet. With D9's 35.00 mm pockets the walls are 481 → edge 1.50 / rib ≈ 1.24, 480 → chamfer ≈ 1.2, gap 1.50.

## Source
`docs/plans/2026-12-13-tower-two-tags/SPEC.md` (untracked, the main checkout's plan folder), „Owner decisions (2026-12-13)“.
